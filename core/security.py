import logging
import os

import jwt
from fastapi import Depends, HTTPException, Security, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWKClient

logger = logging.getLogger("ControlTower-Security")

security = HTTPBearer(auto_error=False)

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
    
    # 1. Récupération des ID dynamiques fournis par Azure Container Apps (Zero-Trust)
    TENANT_ID = os.getenv("ENTRA_TENANT_ID")
    CLIENT_ID = os.getenv("ENTRA_CLIENT_ID")
    
    if not TENANT_ID or not CLIENT_ID:
        logger.error("Configuration Azure AD manquante côté serveur.")
        raise HTTPException(status_code=500, detail="Erreur de configuration serveur (OIDC).")

    # 2. Récupération dynamique des clés de signature Microsoft
    JWKS_URL = f"https://login.microsoftonline.com/{TENANT_ID}/discovery/v2.0/keys"
    jwks_client = PyJWKClient(JWKS_URL)
    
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