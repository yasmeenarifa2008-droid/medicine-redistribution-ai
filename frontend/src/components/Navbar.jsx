import React from "react";

function Navbar() {
  return (
    <nav className="top-navbar">

      <div className="navbar-title">
        <h5>Medicine Redistribution AI</h5>
        <p>Smart Healthcare Inventory Platform</p>
      </div>

      <div className="navbar-right">

        <button
          className="notification-btn"
          aria-label="Notifications"
        >
          🔔
        </button>

        <div className="profile">

          <div className="profile-avatar">H</div>

          <div className="profile-info">
            <strong>Harini</strong>
            <small>Organization User</small>
          </div>

        </div>

      </div>

    </nav>
  );
}

export default Navbar;
