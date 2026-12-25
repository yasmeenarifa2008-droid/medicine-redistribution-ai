import { useEffect, useState } from "react";
import { useI18n } from "../i18n/I18nContext";
import { getHealth } from "../services/api";

function getMenuItemsForRole(role, t) {
  const normalized = (role || "PHARMACY").toUpperCase();

  if (normalized === "HOSPITAL") {
    return [
      { name: "Hospital Coordination", label: t("nav.hospital"), icon: "✚" },
      { name: "Organization Messages", label: t("nav.messages"), icon: "💬" },
      { name: "Organizations", label: t("nav.organizations"), icon: "⌂" },
      { name: "Organization Profile", label: t("nav.profile"), icon: "◎" },
      { name: "AI Insights", label: t("nav.ai"), icon: "✦" },
    ];
  }

  if (normalized === "BLOOD_BANK") {
    return [
      { name: "Blood Bank", label: t("nav.bloodBank"), icon: "🩸" },
      { name: "Organization Messages", label: t("nav.messages"), icon: "💬" },
      { name: "Organizations", label: t("nav.organizations"), icon: "⌂" },
      { name: "Organization Profile", label: t("nav.profile"), icon: "◎" },
      { name: "AI Insights", label: t("nav.ai"), icon: "✦" },
    ];
  }

  if (normalized === "NGO") {
    return [
      { name: "NGO Hub", label: t("nav.ngo"), icon: "🤝" },
      { name: "Organization Messages", label: t("nav.messages"), icon: "💬" },
      { name: "Organizations", label: t("nav.organizations"), icon: "⌂" },
      { name: "Organization Profile", label: t("nav.profile"), icon: "◎" },
      { name: "AI Insights", label: t("nav.ai"), icon: "✦" },
    ];
  }

  // Default: PHARMACY — medicine & redistribution workflows only (NO blood-bank/hospital specialist menus)
  return [
    { name: "Dashboard", label: t("nav.dashboard"), icon: "▦" },
    { name: "Inventory", label: t("nav.inventory"), icon: "▤" },
    { name: "Expiry Alerts", label: t("nav.expiry"), icon: "◷" },
    { name: "Demand Forecasting", label: t("nav.forecast"), icon: "↗" },
    { name: "Redistribution", label: t("nav.redistribution"), icon: "⇄" },
    { name: "Organization Messages", label: t("nav.messages"), icon: "💬" },
    { name: "Organizations", label: t("nav.organizations"), icon: "⌂" },
    { name: "Organization Profile", label: t("nav.profile"), icon: "◎" },
    { name: "AI Insights", label: t("nav.ai"), icon: "✦" },
    { name: "Reports", label: t("nav.reports"), icon: "▥" },
  ];
}

function Sidebar({ activePage, setActivePage, organization }) {
  const { t } = useI18n();
  const [health, setHealth] = useState("checking");

  useEffect(() => {
    let active = true;
    const checkHealth = () => {
      getHealth()
        .then(() => {
          if (active) setHealth("online");
        })
        .catch(() => {
          if (active) setHealth("offline");
        });
    };

    checkHealth();
    const intervalId = window.setInterval(checkHealth, 30000);
    return () => {
      active = false;
      window.clearInterval(intervalId);
    };
  }, []);

  const role = (organization?.role || "PHARMACY").toUpperCase();
  const menuItems = getMenuItemsForRole(role, t);

  return (
    <aside className="sidebar">
      <div className="brand">
        <div className="brand-icon">✚</div>
        <div>
          <h4>MedConnect</h4>
          <small>{role.replace("_", " ")} WORKSPACE</small>
        </div>
      </div>

      <p className="menu-heading">MAIN MENU</p>

      <ul className="sidebar-menu">
        {menuItems.map((item) => (
          <li key={item.name}>
            <button
              className={activePage === item.name ? "menu-item active" : "menu-item"}
              onClick={() => setActivePage(item.name)}
            >
              <span className="menu-icon">{item.icon}</span>
              {item.label}
            </button>
          </li>
        ))}
      </ul>

      <div className="sidebar-footer">
        <div className={`status-dot ${health}`}></div>
        <div>
          <strong>
            {health === "online"
              ? "Backend Online"
              : health === "offline"
                ? "Backend Offline"
                : "Checking Backend"}
          </strong>
          <small>
            {health === "online"
              ? "API connection active"
              : health === "offline"
                ? "API connection unavailable"
                : "Checking API connection"}
          </small>
        </div>
      </div>
    </aside>
  );
}

export default Sidebar;
