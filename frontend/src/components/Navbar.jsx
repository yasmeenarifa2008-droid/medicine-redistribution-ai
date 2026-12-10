import React from "react";

function Navbar() {
  return (
    <nav className="top-navbar">
      <div>
        <h5>Medicine Redistribution AI</h5>
        <span>Healthcare Inventory Management</span>
      </div>

      <div className="navbar-right">
        <button className="notification-btn" aria-label="Notifications">
          <span>♧</span>
        </button>

        <div className="profile">
          <div className="profile-avatar">H</div>
          <div>
            <strong>Harini</strong>
            <small>Organization User</small>
          </div>
        </div>
      </div>
    </nav>
  );
}

export default Navbar;
