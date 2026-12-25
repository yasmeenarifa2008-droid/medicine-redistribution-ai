
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { loginOrganization } from "../services/api";

function Login() {
  const navigate = useNavigate();

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [notice] = useState(() => {
    const message = sessionStorage.getItem("auth_notice") || "";
    sessionStorage.removeItem("auth_notice");
    return message;
  });

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError("");

    if (!email.trim() || !password) {
      setError("Please enter your email and password.");
      return;
    }

    setLoading(true);

    try {
      const data = await loginOrganization({
        email: email.trim(),
        password,
      });

      const token = data.access_token || data.token;

      if (!token) {
        throw new Error(
          "Login response did not contain an authentication token."
        );
      }

      sessionStorage.setItem("access_token", token);
      sessionStorage.setItem(
        "organization",
        JSON.stringify(data.organization)
      );

      navigate("/dashboard");
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="auth-page">

      <div className="auth-brand-panel">

        <div className="auth-brand">
          <div className="auth-brand-icon">✚</div>
          <h2>MedConnect</h2>
        </div>

        <div className="auth-brand-content">
          <h1>Smarter Medicine Management.</h1>

          <p>
            Monitor medicine inventory, predict expiry risks
            and coordinate responsible redistribution.
          </p>
        </div>

        <div className="auth-brand-footer">
          Inventory · Forecasting · Responsible redistribution
        </div>

      </div>

      <div className="auth-form-panel">

        <div className="auth-form-container">

          <div className="auth-heading">
            <span>WELCOME BACK</span>

            <h2>Sign in to your account</h2>

            <p>
              Access your medicine inventory dashboard for pharmacies, NGOs,
              healthcare centers, and hospitals with pharmacies.
            </p>
          </div>

          {error && (
            <div className="auth-error" role="alert">
              {error}
            </div>
          )}

          {notice && (
            <div className="auth-error" role="status">
              {notice}
            </div>
          )}

          <form onSubmit={handleSubmit}>

            <div className="form-group-custom">
              <label htmlFor="email">Email Address</label>

              <input
                id="email"
                type="email"
                placeholder="Enter your organization email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                autoComplete="username"
                required
              />
            </div>

            <div className="form-group-custom">
              <label htmlFor="password">Password</label>

              <div className="password-wrapper">

                <input
                  id="password"
                  type={showPassword ? "text" : "password"}
                  placeholder="Enter your password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  autoComplete="current-password"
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

            <button
              type="submit"
              className="auth-submit-btn"
              disabled={loading}
            >
              {loading ? "Signing in..." : "Sign In"}
            </button>

          </form>

          <div className="auth-switch">
            Don't have an account?
            {" "}
            <Link to="/register">Register your organization</Link>
          </div>

          <div className="auth-switch">
            Medical specialist?
            {" "}
            <Link to="/specialist">Open specialist portal</Link>
          </div>

          <div className="auth-switch">
            Administrator?
            {" "}
            <Link to="/admin">Open review portal</Link>
          </div>

          <div className="auth-security-note">
            For pharmacies, NGOs, healthcare centers, and hospitals with pharmacies.
          </div>

        </div>

      </div>

    </div>
  );
}

export default Login;
