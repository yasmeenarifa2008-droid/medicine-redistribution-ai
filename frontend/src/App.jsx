import { useEffect, useState } from "react";
import {
  BrowserRouter,
  Navigate,
  Route,
  Routes,
  useNavigate,
} from "react-router-dom";

import Navbar from "./components/Navbar";
import Sidebar from "./components/Sidebar";
import Login from "./pages/Login";
import Register from "./pages/Register";
import AdminReview from "./pages/AdminReview";
import Dashboard from "./pages/Dashboard";
import Forecast from "./pages/Forecast";
import Inventory from "./pages/Inventory";
import ExpiryAlerts from "./pages/ExpiryAlerts";
import Organizations from "./pages/Organizations";
import Redistribution from "./pages/Redistribution";
import Reports from "./pages/Reports";
import AIAssistant from "./pages/AIAssistant";
import OrganizationProfile from "./pages/OrganizationProfile";
import { getCurrentOrganization, logoutOrganization } from "./services/api";

import "./auth.css";

function ProtectedRoute({ children }) {
  const [authorized, setAuthorized] = useState(null);

  useEffect(() => {
    let active = true;
    const token = sessionStorage.getItem("access_token");

    if (!token) {
      return () => {
        active = false;
      };
    }

    getCurrentOrganization()
      .then((organization) => {
        if (!active) return;
        sessionStorage.setItem("organization", JSON.stringify(organization));
        setAuthorized(true);
      })
      .catch((error) => {
        if (!active) return;
        sessionStorage.removeItem("access_token");
        sessionStorage.removeItem("organization");
        sessionStorage.setItem("auth_notice", error.message);
        setAuthorized(false);
      });

    return () => {
      active = false;
    };
  }, []);

  if (!sessionStorage.getItem("access_token")) {
    return <Navigate to="/login" replace />;
  }
  if (authorized === null) {
    return <div className="app-loading">Checking your session...</div>;
  }
  return authorized ? children : <Navigate to="/login" replace />;
}

function MainLayout() {
  const navigate = useNavigate();
  const [activePage, setActivePage] = useState("Dashboard");
  const [organization] = useState(() => {
    try {
      return JSON.parse(sessionStorage.getItem("organization") || "null");
    } catch {
      return null;
    }
  });

  const handleLogout = async () => {
    let notice = "";
    try {
      await logoutOrganization();
    } catch (error) {
      notice = `Local sign-out completed; server session revocation failed: ${error.message}`;
    } finally {
      sessionStorage.removeItem("access_token");
      sessionStorage.removeItem("organization");
      if (notice) sessionStorage.setItem("auth_notice", notice);
      navigate("/login", { replace: true });
    }
  };

  const pages = {
    Dashboard: <Dashboard />,
    Organizations: <Organizations />,
    "Organization Profile": <OrganizationProfile />,
    Inventory: <Inventory />,
    "Expiry Alerts": <ExpiryAlerts />,
    "Demand Forecasting": <Forecast organization={organization} />,
    Redistribution: <Redistribution organization={organization} />,
    "AI Insights": <AIAssistant organization={organization} />,
    Reports: <Reports organization={organization} />,
  };

  return (
    <div className="app-container">
      <Sidebar activePage={activePage} setActivePage={setActivePage} />

      <main className="main-section">
        <Navbar organization={organization} onLogout={handleLogout} />
        <div className="content-area">
          {pages[activePage] || <Dashboard />}
        </div>
      </main>
    </div>
  );
}

function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<Navigate to="/login" replace />} />
        <Route path="/login" element={<Login />} />
        <Route path="/register" element={<Register />} />
        <Route path="/admin" element={<AdminReview />} />
        <Route
          path="/dashboard"
          element={
            <ProtectedRoute>
              <MainLayout />
            </ProtectedRoute>
          }
        />
        <Route path="*" element={<Navigate to="/login" replace />} />
      </Routes>
    </BrowserRouter>
  );
}

export default App;
