import { API_URL } from "@/lib/api";
export default function ErrorBox({ offline, message }: { offline: boolean; message: string }) {
  if (offline) {
    return (
      <div className="errbox" role="alert">
        <b>The backend is not running.</b>
        <p style={{ margin: "6px 0" }}>This page talks to the MandatePay API at <code>{API_URL}</code>. Start it from the project folder:</p>
        <p style={{ margin: 0 }}><code>cd backend && uvicorn app.main:app --port 8000</code></p>
        <p style={{ margin: "6px 0 0" }}>No backend yet? Run <code>npm run mock</code> in this folder for a demo API.</p>
      </div>
    );
  }
  return <div className="errbox" role="alert">{message}</div>;
}
