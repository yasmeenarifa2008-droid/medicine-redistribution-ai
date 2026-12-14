function Navbar({ organization, onLogout }) {
  const displayName = organization?.name || "Organization";

  return (
    <nav className="top-navbar">

      <div className="navbar-title">
        <h5>MedConnect</h5>
        <p>Medicine coordination platform</p>
      </div>

      <div className="navbar-right">

        <button
          className="notification-btn"
          aria-label="Notifications"
        >
          🔔
        </button>

        <div className="profile">

          <div className="profile-avatar">
            {displayName.charAt(0).toUpperCase()}
          </div>

          <div className="profile-info">
            <strong>{displayName}</strong>
            <small>Organization User</small>
          </div>

        </div>

        <button className="btn btn-outline-secondary btn-sm" onClick={onLogout}>
          Sign out
        </button>

      </div>

    </nav>
  );
}

export default Navbar;
