import { useEffect, useState } from "react";
import {
  getOrganizationProfile,
  updateOrganizationProfile,
  uploadOrganizationCertificate,
} from "../services/api";

const LANGUAGE_OPTIONS = [
  { code: "en", label: "English" },
  { code: "te", label: "Telugu (తెలుగు)" },
  { code: "hi", label: "Hindi (हिन्दी)" },
  { code: "ta", label: "Tamil (தமிழ்)" },
  { code: "kn", label: "Kannada (ಕನ್ನಡ)" },
  { code: "ml", label: "Malayalam (മലയാളം)" },
  { code: "bn", label: "Bengali (বাংলা)" },
  { code: "mr", label: "Marathi (मराठी)" },
  { code: "ur", label: "Urdu (اردو)" },
];

function OrganizationProfile({ onOrganizationUpdated }) {
  const [profile, setProfile] = useState(null);
  const [form, setForm] = useState({
    location: "",
    address_line: "",
    city: "",
    state: "",
    country: "India",
    postal_code: "",
    phone: "",
    contact_person_name: "",
    contact_designation: "",
    operating_hours: "",
    preferred_language: "en",
    latitude: "",
    longitude: "",
  });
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
        setForm({
          location: data.location || "",
          address_line: data.address_line || "",
          city: data.city || "",
          state: data.state || "",
          country: data.country || "India",
          postal_code: data.postal_code || "",
          phone: data.phone || "",
          contact_person_name: data.contact_person_name || "",
          contact_designation: data.contact_designation || "",
          operating_hours: data.operating_hours || "",
          preferred_language: data.preferred_language || "en",
          latitude: data.latitude ?? "",
          longitude: data.longitude ?? "",
        });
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

  const updateField = (event) => {
    const { name, value } = event.target;
    setForm((prev) => ({ ...prev, [name]: value }));
  };

  const handleProfileSubmit = async (event) => {
    event.preventDefault();
    setError("");
    setNotice("");
    setSaving(true);
    try {
      const result = await updateOrganizationProfile({
        location: form.location.trim(),
        address_line: form.address_line.trim() || null,
        city: form.city.trim() || null,
        state: form.state.trim() || null,
        country: form.country.trim() || "India",
        postal_code: form.postal_code.trim() || null,
        phone: form.phone.trim() || null,
        contact_person_name: form.contact_person_name.trim() || null,
        contact_designation: form.contact_designation.trim() || null,
        operating_hours: form.operating_hours.trim() || null,
        preferred_language: form.preferred_language,
        latitude: form.latitude === "" ? null : Number(form.latitude),
        longitude: form.longitude === "" ? null : Number(form.longitude),
      });
      const updated = result.organization || {
        ...profile,
        is_verified: result.is_verified,
        verification_status: result.verification_status,
      };
      setProfile(updated);
      if (onOrganizationUpdated) onOrganizationUpdated(updated);
      setNotice(result.message);
    } catch (saveError) {
      setError(saveError.message);
    } finally {
      setSaving(false);
    }
  };

  const handleCertificateUpload = async (event) => {
    event.preventDefault();
    const formEl = event.currentTarget;
    const file = formEl.elements.certificate.files[0];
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
      const updated = {
        ...profile,
        is_verified: result.is_verified,
        verification_status: result.verification_status,
        certificates: [result.certificate, ...(profile?.certificates || [])],
      };
      setProfile(updated);
      if (onOrganizationUpdated) onOrganizationUpdated(updated);
      formEl.reset();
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
          <p>Manage verified details, official contacts, location, and language preference.</p>
        </div>
        <span className={`profile-review-status ${profile?.is_verified ? "verified" : ""}`}>
          {profile?.is_verified ? "Verified" : profile?.verification_status || "Pending review"}
        </span>
      </div>

      {error && <div className="alert alert-danger" role="alert">{error}</div>}
      {notice && <div className="alert alert-success" role="status">{notice}</div>}

      <section className="profile-card">
        <h3>{profile?.name}</h3>
        <p className="profile-card-subtitle">
          ID #{profile?.id} · Role: <strong>{profile?.role || profile?.organization_type}</strong> ·
          Official Email: {profile?.contact_email || "Not set"} ·
          Last inventory update:{" "}
          {profile?.last_inventory_update
            ? new Date(profile.last_inventory_update).toLocaleString()
            : "No updates recorded yet"}
        </p>

        <form className="profile-form" onSubmit={handleProfileSubmit}>
          <div className="profile-coordinate-grid">
            <div className="form-group-custom">
              <label htmlFor="contact_person_name">Contact Person</label>
              <input
                id="contact_person_name"
                name="contact_person_name"
                value={form.contact_person_name}
                onChange={updateField}
                maxLength={120}
              />
            </div>
            <div className="form-group-custom">
              <label htmlFor="contact_designation">Designation</label>
              <input
                id="contact_designation"
                name="contact_designation"
                value={form.contact_designation}
                onChange={updateField}
                maxLength={120}
              />
            </div>
          </div>

          <div className="profile-coordinate-grid">
            <div className="form-group-custom">
              <label htmlFor="phone">Official Phone</label>
              <input
                id="phone"
                name="phone"
                value={form.phone}
                onChange={updateField}
                maxLength={20}
              />
            </div>
            <div className="form-group-custom">
              <label htmlFor="operating_hours">Operating Hours</label>
              <input
                id="operating_hours"
                name="operating_hours"
                value={form.operating_hours}
                onChange={updateField}
                placeholder="e.g. Mon-Sat 9:00 AM - 9:00 PM"
                maxLength={120}
              />
            </div>
          </div>

          <div className="form-group-custom">
            <label htmlFor="organization-location">Display Address / Location</label>
            <textarea
              id="organization-location"
              name="location"
              value={form.location}
              onChange={updateField}
              maxLength={150}
              rows={2}
              required
            />
          </div>

          <div className="profile-coordinate-grid">
            <div className="form-group-custom">
              <label htmlFor="city">City</label>
              <input id="city" name="city" value={form.city} onChange={updateField} maxLength={100} />
            </div>
            <div className="form-group-custom">
              <label htmlFor="state">State</label>
              <input id="state" name="state" value={form.state} onChange={updateField} maxLength={100} />
            </div>
          </div>

          <div className="profile-coordinate-grid">
            <div className="form-group-custom">
              <label htmlFor="country">Country</label>
              <input id="country" name="country" value={form.country} onChange={updateField} maxLength={100} />
            </div>
            <div className="form-group-custom">
              <label htmlFor="postal_code">Postal Code</label>
              <input id="postal_code" name="postal_code" value={form.postal_code} onChange={updateField} maxLength={20} />
            </div>
          </div>

          <div className="profile-coordinate-grid">
            <div className="form-group-custom">
              <label htmlFor="organization-latitude">Latitude</label>
              <input
                id="organization-latitude"
                name="latitude"
                type="number"
                min="-90"
                max="90"
                step="any"
                value={form.latitude}
                onChange={updateField}
                placeholder="e.g. 16.9891"
              />
            </div>
            <div className="form-group-custom">
              <label htmlFor="organization-longitude">Longitude</label>
              <input
                id="organization-longitude"
                name="longitude"
                type="number"
                min="-180"
                max="180"
                step="any"
                value={form.longitude}
                onChange={updateField}
                placeholder="e.g. 82.2475"
              />
            </div>
          </div>

          <div className="form-group-custom">
            <label htmlFor="preferred_language">Preferred Language</label>
            <select
              id="preferred_language"
              name="preferred_language"
              value={form.preferred_language}
              onChange={updateField}
            >
              {LANGUAGE_OPTIONS.map((lang) => (
                <option key={lang.code} value={lang.code}>
                  {lang.label}
                </option>
              ))}
            </select>
          </div>

          <p className="profile-help">
            Enter both coordinates or leave both blank. Changing address or map coordinates on a
            verified organization returns it to pending review; updating language or operating hours does not.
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
