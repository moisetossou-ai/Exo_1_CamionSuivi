import logging
import os
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, Security, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWKClient

from state_store import get_all_rbac_assignments, save_rbac_assignment

logger = logging.getLogger("ControlTower-Security")

security = HTTPBearer(auto_error=False)

# Verrou en mémoire pour ne pas interroger Cosmos DB à chaque requête
_rbac_bootstrapped = False


def verify_azure_token(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None, Security(security)
    ] = None,
):
    global _rbac_bootstrapped
    if not credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="En-tête d'autorisation manquant. Connexion requise.",
        )

    token = credentials.credentials
    TENANT_ID = os.getenv("ENTRA_TENANT_ID")
    CLIENT_ID = os.getenv("ENTRA_CLIENT_ID")

    if not TENANT_ID or not CLIENT_ID:
        raise HTTPException(
            status_code=500, detail="Erreur de configuration serveur (OIDC)."
        )

    JWKS_URL = f"https://login.microsoftonline.com/{TENANT_ID}/discovery/v2.0/keys"
    jwks_client = PyJWKClient(JWKS_URL)

    try:
        signing_key = jwks_client.get_signing_key_from_jwt(token)
        valid_issuers = [
            f"https://login.microsoftonline.com/{TENANT_ID}/v2.0",
            f"https://sts.windows.net/{TENANT_ID}/",
        ]
        payload = jwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256"],
            audience=[CLIENT_ID, f"api://{CLIENT_ID}"],
            issuer=valid_issuers,
            options={
                "verify_signature": True,
                "verify_aud": True,
                "verify_iss": True,
                "verify_exp": True,
            },
        )

        identifier = (
            payload.get("preferred_username")
            or payload.get("upn")
            or payload.get("email")
            or payload.get("name")
            or payload.get("sub")
        )
        if identifier:
            identifier = identifier.lower()

        # 1. Lecture des rôles depuis Cosmos DB
        existing_roles = get_all_rbac_assignments()
        user_db_roles = []

        for r in existing_roles:
            if r.get("identifier") == identifier:
                user_db_roles.extend(r.get("roles", []))

        # --- LOGIQUE FIRST-USER BOOTSTRAP (ÉLARGIE) ---
        if not _rbac_bootstrapped:
            # Si aucun utilisateur n'existe en base, le premier connecté devient Admin
            if not any(r.get("entity_type") == "USER" for r in existing_roles):
                if identifier:
                    logger.info(
                        f"🚀 Bootstrap Initial : Promotion de {identifier} en tant qu'Admin Global."
                    )
                    save_rbac_assignment(identifier, "USER", ["Admin.All"])
                    user_db_roles.append("Admin.All")
                else:
                    logger.error(
                        "❌ Bootstrap échoué : Aucun identifiant trouvé dans le jeton Entra ID."
                    )
            _rbac_bootstrapped = True
        # ------------------------------------------------------

        # 3. Injection systématique des rôles Cosmos DB dans le payload de la requête
        payload_roles = payload.get("roles", [])
        payload["roles"] = list(set(payload_roles + user_db_roles))

        return payload
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Jeton expiré."
        )
    except (jwt.InvalidAudienceError, jwt.InvalidIssuerError) as e:
        logger.warning(f"Rejet strict JWKS ({type(e).__name__}): {e}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Jeton invalide (émetteur/audience).",
        )
    except Exception as e:  # noqa: BLE001
        logger.error(f"Rejet de sécurité : {e}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Jeton falsifié."
        )


def require_admin_or_manager(
    payload: Annotated[dict, Depends(verify_azure_token)],
):
    roles = payload.get("roles", [])
    # CORRECTION : Prise en charge du rôle "Admin.All" injecté par le Bootstrap
    if (
        "Admin.All" not in roles
        and "Fleet.Admin.All" not in roles
        and "Fleet.Operations.Manager" not in roles
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Privilèges insuffisants."
        )
    return payload
