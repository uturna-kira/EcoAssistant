import os
from dotenv import load_dotenv

load_dotenv()

VK_TOKEN = os.getenv("VK_TOKEN", "")
GROUP_ID = int(os.getenv("GROUP_ID", "0"))
ALLOWED_USERS = [int(x) for x in os.getenv("ALLOWED_USERS", "").split(",") if x.strip().isdigit()]
COORDINATORS = [int(x) for x in os.getenv("COORDINATORS", "").split(",") if x.strip().isdigit()]