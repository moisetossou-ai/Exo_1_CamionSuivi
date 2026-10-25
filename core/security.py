import logging
import os

import jwt
from fastapi import Depends, HTTPException, Security, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWKClient

logger = logging.getLogger("ControlTower-Security")

security = HTTPBearer(auto_error=False)

TENANT_ID = os.getenv("AZURE_TENANT_ID", "0ae64439-b7eb-4d9b-97bd-fa2e2ae661a5")
CLIENT_ID = os.getenv("AZURE_CLIENT_ID", "11a42419-6bd0-4c38-94de-babffa256981")

JWKS_URL = f"https://login.microsoftonline.com/{TENANT_ID}/discovery/v2.0/keys"
jwks_client = PyJWKClient(JWKS_URL)


def verify_azure_token(credentials: HTTPAuthorizationCredentials | None = Security(security)):  # noqa: B008
    """
    Validation stricte de production (Zero-Trust). Aucun fallback autorisé.
    1. Validation cryptographique via JWKS Microsoft (RS256, Audience, Issuer, Exp).
    """
    if not credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="En-tête d'autorisation manquant. Connexion requise."
        )

    token = credentials.credentials
    
    try:
        signing_key = jwks_client.get_signing_key_from_jwt(token)
        valid_issuers = [
            f"https://login.microsoftonline.com/{TENANT_ID}/v2.0",
            f"https://sts.windows.net/{TENANT_ID}/"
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
            }
        )
        return payload
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Le jeton Microsoft Entra ID a expiré. Veuillez vous reconnecter."
        )
    except (jwt.InvalidAudienceError, jwt.InvalidIssuerError) as e:
        logger.warning(f"Rejet strict JWKS ({type(e).__name__}): {e}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Jeton invalide (émetteur ou audience non reconnue)."
        )
    except Exception as e:  # noqa: BLE001
        logger.error(f"Rejet de sécurité : {e}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Jeton invalide, expiré ou falsifié."
        )


def require_admin_or_manager(payload: dict = Depends(verify_azure_token)):  # noqa: B008
    """Contrôle RBAC serveur : Vérifie que l'utilisateur possède les droits d'injection."""
    roles = payload.get("roles", [])
    if "Fleet.Admin.All" not in roles and "Fleet.Operations.Manager" not in roles:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, 
            detail="Privilèges insuffisants. Rôle Administrateur ou Manager requis."
        )
    return payload