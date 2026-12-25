import LanguageSelector from "./LanguageSelector";
import NotificationBell from "./NotificationBell";
import { useI18n } from "../i18n/I18nContext";

const ROLE_DISPLAY = {
  PHARMACY: "Pharmacy",
  HOSPITAL: "Hospital",
  SPECIALIST: "Specialist",
  BLOOD_BANK: "Blood Bank",
  NGO: "NGO",
  PLATFORM_ADMIN: "Platform Admin",
};

function Navbar({ organization, onLogout, onNavigate }) {
  const { t } = useI18n();
  const displayName = organization?.name || "Organization";
  const roleLabel =
    ROLE_DISPLAY[organization?.role] || organization?.organization_type || "Organization";
  const verified = Boolean(organization?.is_verified);

  return (
    <nav className="top-navbar">

      <div className="navbar-title">
        <h5>MedConnect</h5>
        <p>{t("app.subtitle")}</p>
      </div>

      <div className="navbar-right">

        <LanguageSelector />

        <span
          className={`badge ${verified ? "bg-success" : "bg-warning text-dark"}`}
          title={verified ? "Verified organization" : "Pending administrator verification"}
        >
          {verified ? t("status.verified") : t("status.pending")}
        </span>

        <NotificationBell organization={organization} onNavigate={onNavigate} />

        <div className="profile">

          <div className="profile-avatar">
            {displayName.charAt(0).toUpperCase()}
          </div>

          <div className="profile-info">
            <strong>{displayName}</strong>
            <small>{roleLabel}</small>
          </div>

        </div>

        <button className="btn btn-outline-secondary btn-sm" onClick={onLogout}>
          {t("auth.signOut")}
        </button>

      </div>

    </nav>
  );
}

export default Navbar;
