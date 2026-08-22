// Single place to point the frontend at your backend deployment.
// For local dev: run the FastAPI backend (see backend/README) then leave this as-is.
const API_BASE = window.location.hostname === "localhost" || window.location.hostname === "127.0.0.1"
  ? "http://localhost:8000"
  : "https://YOUR-DEPLOYED-BACKEND-URL"; // <-- replace when you deploy the backend

const MAX_AOI_KM2 = 1.0;
