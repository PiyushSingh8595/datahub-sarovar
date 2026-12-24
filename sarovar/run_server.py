import sys
import os

# Add project root to path (works locally and in Docker)
project_root = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, project_root)
os.chdir(project_root)

import uvicorn
from api.main import app

if __name__ == "__main__":
    host = os.environ.get("SAROVAR_HOST", "0.0.0.0")
    port = int(os.environ.get("SAROVAR_PORT", "3000"))
    uvicorn.run(app, host=host, port=port, log_level="info")
