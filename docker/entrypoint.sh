#!/bin/sh
# Bring the database schema up to date, then start whatever command was given (the API by default).
set -e
alembic upgrade head
exec "$@"
