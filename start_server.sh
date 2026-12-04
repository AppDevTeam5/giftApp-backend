#!/bin/sh
cd src
export FLASK_APP=app
flask db upgrade
exec gunicorn --preload -w 4 -b 0.0.0.0:8000 app:app
