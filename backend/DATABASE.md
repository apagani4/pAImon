# Persistencia del backend

El backend contiene modelos SQLAlchemy, sesiones Psycopg y revisiones Alembic
para el catálogo y las cuentas opcionales. La aplicación no ejecuta migraciones
automáticas ni `create_all()` durante el arranque.

La ruta `/health` no necesita abrir una conexión a PostgreSQL. El catálogo y las
cuentas sí requieren una instalación PostgreSQL configurada por el operador; la
configuración operativa, los roles, las credenciales y los permisos de una
instancia real no forman parte de este repositorio.

La recuperación BM25 y la conversación de la demo no se guardan en la base de
datos en este prototipo. No se debe interpretar la presencia de modelos o
migraciones como evidencia de que una base exista, que una migración se haya
aplicado o que el aislamiento multiusuario esté validado.

Para una instalación real habrá que documentar de forma independiente
el esquema, los roles mínimos, la revisión de permisos, las migraciones, las
copias de seguridad y las políticas de retención. No usar este repositorio como
procedimiento de producción.
