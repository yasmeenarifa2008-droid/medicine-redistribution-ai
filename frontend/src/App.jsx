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
import HospitalDashboard from "./pages/HospitalDashboard";
import BloodBankDashboard from "./pages/BloodBankDashboard";
import NgoDashboard from "./pages/NgoDashboard";
import OrganizationMessages from "./pages/OrganizationMessages";
import SpecialistPortal from "./pages/SpecialistPortal";
import { I18nProvider } from "./i18n/I18nContext";
import { getCurrentOrganization, logoutOrganization } from "./services/api";

import "./auth.css";

function defaultPageForRole(role) {
  const r = (role || "PHARMACY").toUpperCase();
  if (r === "HOSPITAL") return "Hospital Coordination";
  if (r === "BLOOD_BANK") return "Blood Bank";
  if (r === "NGO") return "NGO Hub";
  return "Dashboard";
}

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
  const [organization, setOrganization] = useState(() => {
    try {
      return JSON.parse(sessionStorage.getItem("organization") || "null");
    } catch {
      return null;
    }
  });
  const role = (organization?.role || "PHARMACY").toUpperCase();
  const [activePage, setActivePage] = useState(() => defaultPageForRole(role));
  const [pendingChatContext, setPendingChatContext] = useState(null);

  const handleOpenConversation = (context) => {
    setPendingChatContext(context || null);
    setActivePage("Organization Messages");
  };

  const handleOrganizationUpdated = (updatedOrg) => {
    if (!updatedOrg) return;
    setOrganization(updatedOrg);
    sessionStorage.setItem("organization", JSON.stringify(updatedOrg));
  };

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

  const commonPages = {
    "Organization Messages": (
      <OrganizationMessages
        organization={organization}
        initialContext={pendingChatContext}
        onContextConsumed={() => setPendingChatContext(null)}
      />
    ),
    Organizations: (
      <Organizations
        organization={organization}
        onOpenConversation={handleOpenConversation}
      />
    ),
    "Organization Profile": (
      <OrganizationProfile
        organization={organization}
        onOrganizationUpdated={handleOrganizationUpdated}
      />
    ),
    "AI Insights": <AIAssistant organization={organization} />,
  };

  let rolePages;
  if (role === "HOSPITAL") {
    rolePages = {
      "Hospital Coordination": (
        <HospitalDashboard
          organization={organization}
          onOpenConversation={handleOpenConversation}
        />
      ),
      ...commonPages,
    };
  } else if (role === "BLOOD_BANK") {
    rolePages = {
      "Blood Bank": <BloodBankDashboard organization={organization} />,
      ...commonPages,
    };
  } else if (role === "NGO") {
    rolePages = {
      "NGO Hub": <NgoDashboard organization={organization} />,
      ...commonPages,
    };
  } else {
    rolePages = {
      Dashboard: <Dashboard organization={organization} />,
      Inventory: <Inventory organization={organization} />,
      "Expiry Alerts": <ExpiryAlerts organization={organization} />,
      "Demand Forecasting": <Forecast organization={organization} />,
      Redistribution: (
        <Redistribution
          organization={organization}
          onOpenConversation={handleOpenConversation}
        />
      ),
      ...commonPages,
      Reports: <Reports organization={organization} />,
    };
  }

  const fallbackPage = defaultPageForRole(role);
  const currentView = rolePages[activePage] || rolePages[fallbackPage];

  return (
    <I18nProvider initialLanguage={organization?.preferred_language}>
      <div className="app-container">
        <Sidebar activePage={activePage} setActivePage={setActivePage} organization={organization} />

        <main className="main-section">
          <Navbar organization={organization} onLogout={handleLogout} onNavigate={setActivePage} />
          <div className="content-area">{currentView}</div>
        </main>
      </div>
    </I18nProvider>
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
        <Route path="/specialist" element={<SpecialistPortal />} />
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
