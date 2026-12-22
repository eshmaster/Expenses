"""Point the app at a throwaway database before anything imports it."""

import os
import tempfile

os.environ["DATABASE_PATH"] = os.path.join(tempfile.mkdtemp(prefix="expenses-test-"), "test.db")
os.environ["DB_ENCRYPTION_KEY"] = "test-only"
os.environ["UTC_OFFSET_HOURS"] = "8"
os.environ["OPENAI_API_KEY"] = ""
