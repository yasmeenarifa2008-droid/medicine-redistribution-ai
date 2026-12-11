function Sidebar({ activePage, setActivePage }) {

  const menuItems = [
    { name: "Dashboard", icon: "▦" },
    { name: "Inventory", icon: "▤" },
    { name: "Expiry Alerts", icon: "◷" },
    { name: "AI Agent", icon: "✦" },
    { name: "Redistribution", icon: "⇄" },
    { name: "Approvals", icon: "✓" },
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

        <div className="status-dot"></div>

        <div>
          <strong>System Online</strong>
          <small>Inventory monitoring active</small>
        </div>

      </div>

    </aside>

  );
}

export default Sidebar;
