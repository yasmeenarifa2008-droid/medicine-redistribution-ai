
import { useState } from "react";
import {
  BrowserRouter,
  Routes,
  Route,
  Navigate,
} from "react-router-dom";

import Navbar from "./components/Navbar";
import Sidebar from "./components/Sidebar";
import Login from "./pages/Login";
import Register from "./pages/Register";
import Dashboard from "./pages/Dashboard";
import Inventory from "./pages/Inventory";
import ExpiryAlerts from "./pages/ExpiryAlerts";
import Redistribution from "./pages/Redistribution";
import Reports from "./pages/Reports";
import Agent from "./pages/Agent";
import Approvals from "./pages/Approvals";

import "./auth.css";

function ProtectedRoute({ children }) {
  const token = sessionStorage.getItem("access_token");

  return token ? children : <Navigate to="/login" replace />;
}

function MainLayout() {
  const [activePage, setActivePage] = useState("Dashboard");

  return (
    <div className="app-container">
      <Sidebar
        activePage={activePage}
        setActivePage={setActivePage}
      />

      <main className="main-section">
        <Navbar />

        <div className="content-area">
          {activePage === "Dashboard" ? (
            <Dashboard />
          ) : activePage === "Inventory" ? (
            <Inventory />
          ) : activePage === "Expiry Alerts" ? (
            <ExpiryAlerts />
          ) : activePage === "Redistribution" ? (
            <Redistribution />
          ) : activePage === "AI Agent" ? (
            <Agent />
          ) : activePage === "Approvals" ? (
            <Approvals />
          ) : activePage === "Reports" ? (
            <Reports />
          ) : (
            <div className="placeholder-card">
              <h3>{activePage}</h3>
              <p>
                This module will be developed in the upcoming phase.
              </p>
            </div>
          )}
        </div>
      </main>
    </div>
  );
}

function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route
          path="/"
          element={<Navigate to="/login" replace />}
        />

        <Route path="/login" element={<Login />} />

        <Route path="/register" element={<Register />} />

        <Route
          path="/dashboard"
          element={
            <ProtectedRoute>
              <MainLayout />
            </ProtectedRoute>
          }
        />

        <Route
          path="*"
          element={<Navigate to="/login" replace />}
        />
      </Routes>
    </BrowserRouter>
  );
}

export default App;
