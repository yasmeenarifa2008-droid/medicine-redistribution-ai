
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { registerOrganization } from "../services/api";

function Register() {
  const navigate = useNavigate();

  const [formData, setFormData] = useState({
    organization_name: "",
    organization_type: "",
    email: "",
    contact: "",
    address: "",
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
      !formData.organization_type ||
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
      const organizationData = { ...formData };
      delete organizationData.confirmPassword;

      const response = await registerOrganization({
        ...organizationData,
        organization_name: organizationData.organization_name.trim(),
        email: organizationData.email.trim(),
        contact: organizationData.contact.trim(),
        address: organizationData.address.trim(),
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
          <h1>Join the Medicine Sharing Network.</h1>

          <p>
            Connect pharmacies, NGOs, healthcare centers, and hospitals with
            pharmacies to improve medicine inventory utilization and reduce
            avoidable wastage.
          </p>
        </div>

        <div className="auth-brand-footer">
          Responsible Medicine Redistribution
        </div>

      </div>

      <div className="auth-form-panel">

        <div className="auth-form-container register-container">

          <div className="auth-heading">
            <span>GET STARTED</span>

            <h2>Register your organization</h2>

            <p>
              Create an account for a pharmacy, NGO, healthcare center, or
              hospital with a pharmacy.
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
                Organization Name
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
              <label htmlFor="organization_type">
                Organization Type
              </label>

              <select
                id="organization_type"
                name="organization_type"
                value={formData.organization_type}
                onChange={handleChange}
                required
              >
                <option value="">Select organization type</option>
                <option value="Hospital with Pharmacy">Hospital with Pharmacy</option>
                <option value="Pharmacy">Pharmacy</option>
                <option value="NGO">NGO</option>
                <option value="Healthcare Center">Healthcare Center</option>
              </select>
            </div>

            <div className="form-group-custom">
              <label htmlFor="register_email">Email Address</label>

              <input
                id="register_email"
                name="email"
                type="email"
                placeholder="Enter email address"
                value={formData.email}
                onChange={handleChange}
                autoComplete="email"
                required
              />
            </div>

            <div className="form-group-custom">
              <label htmlFor="contact">Contact Number</label>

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

            <div className="form-group-custom">
              <label htmlFor="address">Organization Address</label>

              <textarea
                id="address"
                name="address"
                placeholder="Enter complete address"
                value={formData.address}
                onChange={handleChange}
                rows="3"
                required
              />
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
                Administrator verification is still required before your
                organization can participate in redistribution. After signing
                in, submit certificates and map coordinates from Organization Profile.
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
