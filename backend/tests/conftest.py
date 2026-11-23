"""Réglage obligatoire de l'application : aucun test ne se connecte réellement à cette base."""
import os

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://test@localhost/test")
