import { useEffect, useState } from "react";
import {
  getOrganizationProfile,
  updateOrganizationProfile,
  uploadOrganizationCertificate,
} from "../services/api";

function OrganizationProfile() {
  const [profile, setProfile] = useState(null);
  const [location, setLocation] = useState("");
  const [latitude, setLatitude] = useState("");
  const [longitude, setLongitude] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    let active = true;
    getOrganizationProfile()
      .then((data) => {
        if (!active) return;
        setProfile(data);
        setLocation(data.location || "");
        setLatitude(data.latitude ?? "");
        setLongitude(data.longitude ?? "");
      })
      .catch((loadError) => {
        if (active) setError(loadError.message);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const handleProfileSubmit = async (event) => {
    event.preventDefault();
    setError("");
    setNotice("");
    setSaving(true);
    try {
      const result = await updateOrganizationProfile({
        location: location.trim(),
        latitude: latitude === "" ? null : Number(latitude),
        longitude: longitude === "" ? null : Number(longitude),
      });
      setProfile((current) => ({ ...current, is_verified: result.is_verified }));
      setNotice(result.message);
    } catch (saveError) {
      setError(saveError.message);
    } finally {
      setSaving(false);
    }
  };

  const handleCertificateUpload = async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    const file = form.elements.certificate.files[0];
    if (!file) {
      setError("Choose a PDF, PNG, or JPEG certificate to upload.");
      return;
    }
    if (file.size > 10 * 1024 * 1024) {
      setError("Certificate files must be 10 MB or smaller.");
      return;
    }

    setError("");
    setNotice("");
    setUploading(true);
    try {
      const result = await uploadOrganizationCertificate(file);
      setProfile((current) => ({
        ...current,
        is_verified: result.is_verified,
        certificates: [result.certificate, ...current.certificates],
      }));
      form.reset();
      setNotice(result.message);
    } catch (uploadError) {
      setError(uploadError.message);
    } finally {
      setUploading(false);
    }
  };

  if (loading) {
    return <p className="profile-state">Loading organization profile...</p>;
  }

  return (
    <div className="organization-profile-page">
      <div className="page-heading">
        <div>
          <h2>Organization Profile</h2>
          <p>Provide location and verification documents for administrator review.</p>
        </div>
        <span className={`profile-review-status ${profile?.is_verified ? "verified" : ""}`}>
          {profile?.is_verified ? "Verified" : "Pending review"}
        </span>
      </div>

      {error && <div className="alert alert-danger" role="alert">{error}</div>}
      {notice && <div className="alert alert-success" role="status">{notice}</div>}

      <section className="profile-card">
        <h3>{profile?.name}</h3>
        <p className="profile-card-subtitle">
          {profile?.organization_type} · Add a precise address and optional map coordinates.
        </p>
        <form className="profile-form" onSubmit={handleProfileSubmit}>
          <div className="form-group-custom">
            <label htmlFor="organization-location">Organization address</label>
            <textarea
              id="organization-location"
              value={location}
              onChange={(event) => setLocation(event.target.value)}
              maxLength={150}
              rows={3}
              required
            />
          </div>
          <div className="profile-coordinate-grid">
            <div className="form-group-custom">
              <label htmlFor="organization-latitude">Latitude</label>
              <input
                id="organization-latitude"
                type="number"
                min="-90"
                max="90"
                step="any"
                value={latitude}
                onChange={(event) => setLatitude(event.target.value)}
                placeholder="e.g. 12.9716"
              />
            </div>
            <div className="form-group-custom">
              <label htmlFor="organization-longitude">Longitude</label>
              <input
                id="organization-longitude"
                type="number"
                min="-180"
                max="180"
                step="any"
                value={longitude}
                onChange={(event) => setLongitude(event.target.value)}
                placeholder="e.g. 77.5946"
              />
            </div>
          </div>
          <p className="profile-help">
            Enter both coordinates or leave both blank. Updating a verified profile
            returns it to pending review.
          </p>
          <button type="submit" className="primary-btn" disabled={saving}>
            {saving ? "Saving..." : "Save profile"}
          </button>
        </form>
      </section>

      <section className="profile-card">
        <h3>Verification certificates</h3>
        <p className="profile-card-subtitle">
          Documents are stored outside the public web directory and are only
          downloadable by authenticated administrators.
        </p>
        <form className="profile-upload-form" onSubmit={handleCertificateUpload}>
          <input
            type="file"
            name="certificate"
            accept=".pdf,.png,.jpg,.jpeg,application/pdf,image/png,image/jpeg"
            aria-label="Choose a certificate file"
          />
          <button type="submit" className="primary-btn" disabled={uploading}>
            {uploading ? "Uploading..." : "Upload certificate"}
          </button>
        </form>
        <small className="profile-help">
          Accepted: PDF, PNG, or JPEG. Maximum file size: 10 MB.
        </small>
        {profile?.certificates?.length ? (
          <ul className="profile-certificate-list">
            {profile.certificates.map((certificate) => (
              <li key={certificate.id}>
                <span>{certificate.filename}</span>
                <small>
                  {(certificate.size_bytes / 1024).toFixed(0)} KB ·{" "}
                  {new Date(certificate.uploaded_at).toLocaleDateString()}
                </small>
              </li>
            ))}
          </ul>
        ) : (
          <p className="profile-empty">No certificates uploaded yet.</p>
        )}
      </section>
    </div>
  );
}

export default OrganizationProfile;
