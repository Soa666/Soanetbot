"""
Passwort-Hashing Utilities mit bcrypt.
"""
import bcrypt
from typing import Optional


def hash_password(password: str) -> str:
    """
    Hasht ein Passwort mit bcrypt.
    
    Args:
        password: Das zu hashende Passwort
    
    Returns:
        Der bcrypt-Hash als String
    """
    return bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')


def verify_password(password: str, password_hash: str) -> bool:
    """
    Verifiziert ein Passwort gegen einen bcrypt-Hash.
    Unterstützt auch Legacy SHA256-Hashes für Migration.
    
    Args:
        password: Das zu prüfende Passwort
        password_hash: Der gespeicherte Hash (bcrypt oder SHA256)
    
    Returns:
        True wenn Passwort korrekt, False sonst
    """
    if not password or not password_hash:
        return False
    
    # Prüfe ob es ein bcrypt-Hash ist (beginnt mit $2b$ oder $2a$)
    if password_hash.startswith('$2'):
        try:
            return bcrypt.checkpw(password.encode('utf-8'), password_hash.encode('utf-8'))
        except Exception:
            return False
    
    # Legacy SHA256 Support (für Migration)
    import hashlib
    sha256_hash = hashlib.sha256(password.encode()).hexdigest()
    return sha256_hash == password_hash


def migrate_password_hash(old_hash: str, password: str) -> Optional[str]:
    """
    Migriert ein SHA256-Hash zu bcrypt, wenn das Passwort bekannt ist.
    
    Args:
        old_hash: Der alte SHA256-Hash
        password: Das Passwort (für Verifizierung)
    
    Returns:
        Neuer bcrypt-Hash oder None wenn Verifizierung fehlschlägt
    """
    # Verifiziere erst das alte Passwort
    if verify_password(password, old_hash):
        # Erstelle neuen bcrypt-Hash
        return hash_password(password)
    return None










