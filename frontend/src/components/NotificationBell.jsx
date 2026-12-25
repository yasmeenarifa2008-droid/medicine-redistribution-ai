import { useCallback, useEffect, useState } from "react";
import {
  getNotifications,
  markAllNotificationsRead,
  markNotificationRead,
} from "../services/api";

function resolveNotificationPage(note, role) {
  const r = (role || "PHARMACY").toUpperCase();
  const et = (note.entity_type || "").toLowerCase();
  const ev = (note.event_type || "").toUpperCase();

  if (et === "organization_conversation" || ev === "ORG_MESSAGE" || ev === "NEW_CONVERSATION") {
    return "Organization Messages";
  }
  if (r === "NGO" || et.startsWith("ngo") || ev.startsWith("NGO_")) return "NGO Hub";
  if (r === "BLOOD_BANK" || (et === "blood_request" && r === "BLOOD_BANK")) return "Blood Bank";
  if (r === "HOSPITAL" || et === "specialist_request" || ev.includes("SPECIALIST") || ev.includes("BLOOD_")) {
    return "Hospital Coordination";
  }
  return "Redistribution";
}

function NotificationBell({ organization, onNavigate }) {
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [loading, setLoading] = useState(false);

  const loadNotifications = useCallback(async () => {
    setLoading(true);
    try {
      const data = await getNotifications({ limit: 30 });
      setItems(data.notifications || []);
      setUnreadCount(data.unread_count || 0);
    } catch {
      // Quietly ignore polling errors in navbar bell
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    const poll = () => {
      getNotifications({ limit: 30 })
        .then((data) => {
          if (!active) return;
          setItems(data.notifications || []);
          setUnreadCount(data.unread_count || 0);
        })
        .catch(() => {});
    };
    poll();
    const id = window.setInterval(poll, 30000);
    return () => {
      active = false;
      window.clearInterval(id);
    };
  }, []);

  const handleToggle = () => {
    const next = !open;
    setOpen(next);
    if (next) loadNotifications();
  };

  const handleItemClick = async (note) => {
    if (!note.is_read) {
      try {
        await markNotificationRead(note.id);
        setItems((prev) => prev.map((n) => (n.id === note.id ? { ...n, is_read: true } : n)));
        setUnreadCount((c) => Math.max(0, c - 1));
      } catch {
        // ignore
      }
    }
    if (onNavigate) {
      onNavigate(resolveNotificationPage(note, organization?.role));
    }
    setOpen(false);
  };

  const handleReadAll = async () => {
    try {
      await markAllNotificationsRead();
      setItems((prev) => prev.map((n) => ({ ...n, is_read: true })));
      setUnreadCount(0);
    } catch {
      // ignore
    }
  };

  return (
    <div style={{ position: "relative" }}>
      <button
        type="button"
        className="notification-btn"
        aria-label={`Notifications (${unreadCount} unread)`}
        title="Notifications (polled every 30 seconds)"
        onClick={handleToggle}
        style={{ position: "relative" }}
      >
        🔔
        {unreadCount > 0 && (
          <span
            className="badge bg-danger rounded-pill"
            style={{
              position: "absolute",
              top: "-4px",
              right: "-6px",
              fontSize: "0.65rem",
            }}
          >
            {unreadCount > 99 ? "99+" : unreadCount}
          </span>
        )}
      </button>

      {open && (
        <div
          className="card mc-notif-popover"
          style={{
            position: "absolute",
            right: 0,
            top: "115%",
            width: "350px",
            maxHeight: "440px",
            overflowY: "auto",
            zIndex: 1050,
          }}
        >
          <div className="card-header d-flex justify-content-between align-items-center py-2">
            <div>
              <strong className="small">Notifications ({unreadCount} unread)</strong>
              <div className="text-muted" style={{ fontSize: "0.68rem" }}>Auto-refreshes every 30s (polling)</div>
            </div>
            <div className="d-flex gap-1 align-items-center">
              {unreadCount > 0 && (
                <button type="button" className="btn btn-link btn-sm p-0 me-2" onClick={handleReadAll}>
                  Mark all read
                </button>
              )}
              <button type="button" className="btn-close btn-sm" aria-label="Close notifications" onClick={() => setOpen(false)} />
            </div>
          </div>
          <div className="list-group list-group-flush">
            {loading && items.length === 0 ? (
              <div className="p-3 small text-muted text-center">Loading notifications...</div>
            ) : items.length === 0 ? (
              <div className="p-3 small text-muted text-center">No notifications yet.</div>
            ) : (
              items.map((note) => (
                <button
                  key={note.id}
                  type="button"
                  onClick={() => handleItemClick(note)}
                  className={`list-group-item list-group-item-action text-start py-2 ${
                    note.is_read ? "" : "bg-light"
                  }`}
                >
                  <div className="d-flex justify-content-between align-items-center gap-2">
                    <strong className="small">{note.title}</strong>
                    {!note.is_read && <span className="badge bg-primary">New</span>}
                  </div>
                  <div className="small text-muted">{note.body}</div>
                  <div className="text-muted" style={{ fontSize: "0.7rem" }}>
                    {note.created_at ? new Date(note.created_at).toLocaleString() : ""} · Click to open
                  </div>
                </button>
              ))
            )}
          </div>
        </div>
      )}
    </div>
  );
}

export default NotificationBell;
