import { useEffect, useState } from "react";
import { getRequestMessages, sendRequestMessage } from "../services/api";

function RequestThread({ requestId, currentOrgId, onClose }) {
  const [messages, setMessages] = useState([]);
  const [participants, setParticipants] = useState([]);
  const [body, setBody] = useState("");
  const [loading, setLoading] = useState(true);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    getRequestMessages(requestId)
      .then((data) => {
        if (!active) return;
        setMessages(data.messages || []);
        setParticipants(data.participants || []);
        setError("");
      })
      .catch((err) => {
        if (active) setError(err.message);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [requestId]);

  const handleSend = async (e) => {
    e.preventDefault();
    if (!body.trim() || sending) return;
    setSending(true);
    setError("");
    try {
      const sent = await sendRequestMessage(requestId, { body: body.trim() });
      setMessages((prev) => [...prev, sent]);
      setBody("");
    } catch (err) {
      setError(err.message);
    } finally {
      setSending(false);
    }
  };

  return (
    <div className="card mt-3 border-primary">
      <div className="card-header d-flex justify-content-between align-items-center bg-light">
        <div>
          <strong>Request #{requestId} Communication &amp; Activity</strong>
          {participants.length > 0 && (
            <div className="small text-muted">
              Authorized participants:{" "}
              {participants
                .map((p) => `${p.name}${p.phone ? ` (${p.phone})` : ""}`)
                .join(" · ")}
            </div>
          )}
        </div>
        {onClose && (
          <button type="button" className="btn-close" aria-label="Close thread" onClick={onClose} />
        )}
      </div>
      <div className="card-body" style={{ maxHeight: "320px", overflowY: "auto" }}>
        {error && <div className="alert alert-danger py-2 small">{error}</div>}
        {loading ? (
          <p className="small text-muted mb-0">Loading messages...</p>
        ) : messages.length === 0 ? (
          <p className="small text-muted mb-0">No messages yet.</p>
        ) : (
          <div className="d-flex flex-column gap-2">
            {messages.map((m) => {
              const isEvent = m.message_type !== "CHAT";
              const isSelf = m.sender_organization_id === currentOrgId;
              return (
                <div
                  key={m.id}
                  className={`p-2 rounded small ${
                    isEvent
                      ? "bg-light border text-muted"
                      : isSelf
                        ? "bg-primary text-white align-self-end"
                        : "bg-body-secondary align-self-start"
                  }`}
                  style={{ maxWidth: isEvent ? "100%" : "80%" }}
                >
                  <div className="fw-semibold" style={{ fontSize: "0.75rem" }}>
                    {isEvent ? `[${m.message_type}] ` : ""}
                    {m.sender_name}
                    {" · "}
                    {m.created_at ? new Date(m.created_at).toLocaleString() : ""}
                  </div>
                  <div>{m.body}</div>
                </div>
              );
            })}
          </div>
        )}
      </div>
      <form className="card-footer d-flex gap-2" onSubmit={handleSend}>
        <input
          type="text"
          className="form-control form-control-sm"
          placeholder="Write a message to authorized participants..."
          value={body}
          onChange={(e) => setBody(e.target.value)}
          maxLength={2000}
          disabled={sending}
        />
        <button type="submit" className="btn btn-sm btn-primary" disabled={sending || !body.trim()}>
          {sending ? "Sending..." : "Send"}
        </button>
      </form>
    </div>
  );
}

export default RequestThread;
