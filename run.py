import uvicorn
from backend.config import HOSPITAL_HOST, HOSPITAL_PORT

if __name__ == "__main__":
    uvicorn.run("backend.main:app", host=HOSPITAL_HOST, port=HOSPITAL_PORT, reload=False, log_level="info")
