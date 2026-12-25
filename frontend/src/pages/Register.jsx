import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { registerOrganization } from "../services/api";

const ROLE_OPTIONS = [
  { value: "PHARMACY", label: "Pharmacy" },
  { value: "HOSPITAL", label: "Hospital" },
  { value: "BLOOD_BANK", label: "Blood Bank" },
  { value: "NGO", label: "NGO" },
];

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

function Register() {
  const navigate = useNavigate();

  const [formData, setFormData] = useState({
    organization_name: "",
    role: "",
    email: "",
    contact: "",
    contact_person_name: "",
    contact_designation: "",
    address: "",
    city: "",
    state: "",
    country: "India",
    postal_code: "",
    operating_hours: "",
    preferred_language: "en",
    password: "",
    confirmPassword: "",
  });

  const [showPassword, setShowPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  const handleChange = (e) => {
    const { name, value } = e.target;

    setFormData((previous) => ({
      ...previous,
      [name]: value,
    }));
  };

  const handleSubmit = async (e) => {
    e.preventDefault();

    setError("");
    setSuccess("");

    if (
      !formData.organization_name.trim() ||
      !formData.role ||
      !formData.email.trim() ||
      !formData.contact.trim() ||
      !formData.address.trim() ||
      !formData.password
    ) {
      setError("Please fill in all required fields.");
      return;
    }

    if (formData.password.length < 8) {
      setError("Password must contain at least 8 characters.");
      return;
    }

    if (formData.password !== formData.confirmPassword) {
      setError("Passwords do not match.");
      return;
    }

    setLoading(true);

    try {
      const selectedRole = ROLE_OPTIONS.find((item) => item.value === formData.role);
      const response = await registerOrganization({
        organization_name: formData.organization_name.trim(),
        organization_type: selectedRole?.label || formData.role,
        role: formData.role,
        email: formData.email.trim(),
        contact: formData.contact.trim(),
        contact_person_name: formData.contact_person_name.trim() || null,
        contact_designation: formData.contact_designation.trim() || null,
        address: formData.address.trim(),
        city: formData.city.trim() || null,
        state: formData.state.trim() || null,
        country: formData.country.trim() || "India",
        postal_code: formData.postal_code.trim() || null,
        operating_hours: formData.operating_hours.trim() || null,
        preferred_language: formData.preferred_language,
        password: formData.password,
      });

      setSuccess(
        `${response.message || "Registration submitted."} Organization ID: ${response.organization_id}.`
      );

      setTimeout(() => {
        navigate("/login");
      }, 2500);

    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="auth-page register-page">

      <div className="auth-brand-panel">

        <div className="auth-brand">
          <div className="auth-brand-icon">✚</div>
          <h2>MedConnect</h2>
        </div>

        <div className="auth-brand-content">
          <h1>Join the Healthcare Coordination Network.</h1>

          <p>
            Connect verified pharmacies, hospitals, blood banks, and NGOs on
            one shared platform to improve resource coordination and reduce
            avoidable wastage.
          </p>
        </div>

        <div className="auth-brand-footer">
          Multi-Organization Healthcare Coordination
        </div>

      </div>

      <div className="auth-form-panel">

        <div className="auth-form-container register-container">

          <div className="auth-heading">
            <span>GET STARTED</span>

            <h2>Register your organization</h2>

            <p>
              Create an account for a pharmacy, hospital, blood bank, or NGO.
            </p>
          </div>

          {error && (
            <div className="auth-error" role="alert">
              {error}
            </div>
          )}

          {success && (
            <div className="auth-success" role="status">
              {success}
            </div>
          )}

          <form onSubmit={handleSubmit}>

            <div className="form-group-custom">
              <label htmlFor="organization_name">
                Registered Organization Name
              </label>

              <input
                id="organization_name"
                name="organization_name"
                type="text"
                placeholder="Enter organization name"
                value={formData.organization_name}
                onChange={handleChange}
                required
              />
            </div>

            <div className="form-group-custom">
              <label htmlFor="role">
                Organization Role
              </label>

              <select
                id="role"
                name="role"
                value={formData.role}
                onChange={handleChange}
                required
              >
                <option value="">Select organization role</option>
                {ROLE_OPTIONS.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </select>
            </div>

            <div className="form-group-custom">
              <label htmlFor="preferred_language">Preferred Language</label>

              <select
                id="preferred_language"
                name="preferred_language"
                value={formData.preferred_language}
                onChange={handleChange}
              >
                {LANGUAGE_OPTIONS.map((lang) => (
                  <option key={lang.code} value={lang.code}>
                    {lang.label}
                  </option>
                ))}
              </select>
            </div>

            <div className="form-group-custom">
              <label htmlFor="register_email">Official Email Address</label>

              <input
                id="register_email"
                name="email"
                type="email"
                placeholder="Enter official email address"
                value={formData.email}
                onChange={handleChange}
                autoComplete="email"
                required
              />
            </div>

            <div className="form-group-custom">
              <label htmlFor="contact">Official Phone Number</label>

              <input
                id="contact"
                name="contact"
                type="tel"
                placeholder="Enter contact number"
                value={formData.contact}
                onChange={handleChange}
                required
              />
            </div>

            <div className="profile-coordinate-grid">
              <div className="form-group-custom">
                <label htmlFor="contact_person_name">Contact Person</label>
                <input
                  id="contact_person_name"
                  name="contact_person_name"
                  type="text"
                  placeholder="Full name"
                  value={formData.contact_person_name}
                  onChange={handleChange}
                />
              </div>
              <div className="form-group-custom">
                <label htmlFor="contact_designation">Designation</label>
                <input
                  id="contact_designation"
                  name="contact_designation"
                  type="text"
                  placeholder="e.g. Chief Pharmacist"
                  value={formData.contact_designation}
                  onChange={handleChange}
                />
              </div>
            </div>

            <div className="form-group-custom">
              <label htmlFor="address">Organization Address</label>

              <textarea
                id="address"
                name="address"
                placeholder="Enter complete address"
                value={formData.address}
                onChange={handleChange}
                rows="2"
                required
              />
            </div>

            <div className="profile-coordinate-grid">
              <div className="form-group-custom">
                <label htmlFor="city">City</label>
                <input
                  id="city"
                  name="city"
                  type="text"
                  placeholder="City"
                  value={formData.city}
                  onChange={handleChange}
                />
              </div>
              <div className="form-group-custom">
                <label htmlFor="state">State</label>
                <input
                  id="state"
                  name="state"
                  type="text"
                  placeholder="State"
                  value={formData.state}
                  onChange={handleChange}
                />
              </div>
            </div>

            <div className="profile-coordinate-grid">
              <div className="form-group-custom">
                <label htmlFor="postal_code">Postal Code</label>
                <input
                  id="postal_code"
                  name="postal_code"
                  type="text"
                  placeholder="PIN / Postal code"
                  value={formData.postal_code}
                  onChange={handleChange}
                />
              </div>
              <div className="form-group-custom">
                <label htmlFor="operating_hours">Operating Hours</label>
                <input
                  id="operating_hours"
                  name="operating_hours"
                  type="text"
                  placeholder="e.g. 9:00 AM - 9:00 PM"
                  value={formData.operating_hours}
                  onChange={handleChange}
                />
              </div>
            </div>

            <div className="form-group-custom">
              <label htmlFor="register_password">Password</label>

              <div className="password-wrapper">
                <input
                  id="register_password"
                  name="password"
                  type={showPassword ? "text" : "password"}
                  placeholder="Create a password"
                  value={formData.password}
                  onChange={handleChange}
                  autoComplete="new-password"
                  minLength="8"
                  required
                />

                <button
                  type="button"
                  className="password-toggle"
                  onClick={() => setShowPassword(!showPassword)}
                >
                  {showPassword ? "Hide" : "Show"}
                </button>
              </div>
            </div>

            <div className="form-group-custom">
              <label htmlFor="confirmPassword">
                Confirm Password
              </label>

              <input
                id="confirmPassword"
                name="confirmPassword"
                type={showPassword ? "text" : "password"}
                placeholder="Confirm your password"
                value={formData.confirmPassword}
                onChange={handleChange}
                autoComplete="new-password"
                required
              />
            </div>

            <div className="verification-note">
              <strong>Sign in immediately</strong>
              <p>
                You can sign in as soon as registration is complete.
                Administrator verification is required before participating in
                real redistribution workflows. Add your address and map coordinates
                from Organization Profile after signing in. Document uploads are
                not supported in this release; verification is completed manually
                by platform administrators.
              </p>
            </div>

            <button
              type="submit"
              className="auth-submit-btn"
              disabled={loading}
            >
              {loading ? "Submitting..." : "Register Organization"}
            </button>

          </form>

          <div className="auth-switch">
            Already registered?
            {" "}
            <Link to="/login">Sign in</Link>
          </div>

        </div>

      </div>

    </div>
  );
}

export default Register;
