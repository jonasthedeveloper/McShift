"""PythonAnywhere WSGI configuration template for McShift.

Copy this content into the WSGI file shown on the PythonAnywhere Web tab
(for example /var/www/USERNAME_pythonanywhere_com_wsgi.py) and replace
USERNAME with your PythonAnywhere username.

Do not commit real secrets here. Put them in the .env file inside the project
folder on PythonAnywhere (chmod 600) or in a file named by SHIFTWISE_ENV_FILE.
Real environment variables always win over .env values.
"""
import os
import sys

# --- Edit these two lines ---------------------------------------------------
USERNAME = "USERNAME"
PROJECT = "/home/%s/shiftwise" % USERNAME
# ----------------------------------------------------------------------------

if PROJECT not in sys.path:
    sys.path.insert(0, PROJECT)
os.chdir(PROJECT)

# Optional: use a private env file outside the project folder.
# os.environ.setdefault("SHIFTWISE_ENV_FILE", "/home/%s/.mcshift_env" % USERNAME)

# Optional: set variables directly instead of using .env.
# os.environ.setdefault("APP_BASE_URL", "https://%s.pythonanywhere.com" % USERNAME)
# os.environ.setdefault("ANTHROPIC_API_KEY", "sk-ant-...")
# os.environ.setdefault("SMTP_HOST", "smtp.gmail.com")
# os.environ.setdefault("SMTP_PORT", "587")
# os.environ.setdefault("SMTP_USERNAME", "no-reply@example.com")
# os.environ.setdefault("SMTP_PASSWORD", "your-app-password")
# os.environ.setdefault("SMTP_FROM", "no-reply@example.com")

from wsgi_app import application  # noqa: E402,F401
