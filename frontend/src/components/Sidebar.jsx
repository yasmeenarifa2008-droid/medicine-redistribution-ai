import { useEffect, useState } from "react";
import { getHealth } from "../services/api";

function Sidebar({ activePage, setActivePage }) {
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

  const menuItems = [
    { name: "Dashboard", icon: "▦" },
    { name: "Organizations", icon: "⌂" },
    { name: "Organization Profile", icon: "◎" },
    { name: "Inventory", icon: "▤" },
    { name: "Expiry Alerts", icon: "◷" },
    { name: "Demand Forecasting", icon: "↗" },
    { name: "Redistribution", icon: "⇄" },
    { name: "AI Insights", icon: "✦" },
    { name: "Reports", icon: "▥" }
  ];

  return (

    <aside className="sidebar">

      <div className="brand">

        <div className="brand-icon">✚</div>

        <div>
          <h4>MedConnect</h4>
          <small>Smart Healthcare</small>
        </div>

      </div>

      <p className="menu-heading">MAIN MENU</p>

      <ul className="sidebar-menu">

        {menuItems.map((item) => (

          <li key={item.name}>

            <button
              className={
                activePage === item.name
                  ? "menu-item active"
                  : "menu-item"
              }
              onClick={() => setActivePage(item.name)}
            >

              <span className="menu-icon">
                {item.icon}
              </span>

              {item.name}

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
