# LabStock

Laboratory stock and equipment management for one lab: reagents, consumables, chemicals, tools and equipment. Django + PostgreSQL, English/Arabic (RTL), light/dark, MS Lab brand.

Status: step 2 of 6 done (items, categories, locations, suppliers, receiving stock, issue, move, discard). Next: alerts and dashboard (step 3).

## Run locally (Windows PowerShell)

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env      # then set SECRET_KEY to a long random string
py manage.py migrate
py manage.py createsuperuser
py manage.py runserver
```

Open http://127.0.0.1:8000/en/ (or `/ar/`). Leave `DATABASE_URL` unset for SQLite, or set a PostgreSQL URL.

## Rebuild the CSS after template changes

`static/css/tailwind.css` is committed. To rebuild: `pip install pytailwindcss` then `tailwindcss -i src/source.css -o static/css/tailwind.css --minify`.

## Checks

```powershell
py manage.py check
py manage.py test
```
