import { useEffect } from "react";
import { Navigate, Route, Routes } from "react-router";
import { AuthPage } from "./components/AuthPage";
import { Workspace } from "./components/Workspace";
import { useAuth } from "./AuthContext";

function ProtectedWorkspace() {
  const { user, loading } = useAuth();
  if (loading) {
    return <div className="boot-screen"><div className="boot-mark">M</div><span>Preparing your research workspace…</span></div>;
  }
  return user ? <Workspace /> : <Navigate to="/login" replace />;
}

export default function App() {
  const { user, loading } = useAuth();

  useEffect(() => {
    document.title = "MedAssist Research";
  }, []);

  return (
    <Routes>
      <Route path="/login" element={
        loading ? <div className="boot-screen"><div className="boot-mark">M</div><span>Loading…</span></div>
          : user ? <Navigate to="/" replace /> : <AuthPage mode="login" />
      } />
      <Route path="/signup" element={
        loading ? <div className="boot-screen"><div className="boot-mark">M</div><span>Loading…</span></div>
          : user ? <Navigate to="/" replace /> : <AuthPage mode="signup" />
      } />
      <Route path="/" element={<ProtectedWorkspace />} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
