import { useCallback, useEffect, useState } from "react";
import {
  getNotifications,
  markAllNotificationsRead,
  markNotificationRead,
} from "../services/api";

function NotificationBell() {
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

  const handleRead = async (id) => {
    try {
      await markNotificationRead(id);
      setItems((prev) => prev.map((n) => (n.id === id ? { ...n, is_read: true } : n)));
      setUnreadCount((c) => Math.max(0, c - 1));
    } catch {
      // ignore
    }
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
        aria-label="Notifications"
        title="In-app notifications"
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
          className="card shadow-lg"
          style={{
            position: "absolute",
            right: 0,
            top: "110%",
            width: "340px",
            maxHeight: "420px",
            overflowY: "auto",
            zIndex: 1050,
          }}
        >
          <div className="card-header d-flex justify-content-between align-items-center py-2">
            <strong className="small">Notifications ({unreadCount} unread)</strong>
            <div className="d-flex gap-1">
              {unreadCount > 0 && (
                <button type="button" className="btn btn-link btn-sm p-0 me-2" onClick={handleReadAll}>
                  Mark all read
                </button>
              )}
              <button type="button" className="btn-close btn-sm" onClick={() => setOpen(false)} />
            </div>
          </div>
          <div className="list-group list-group-flush">
            {loading && items.length === 0 ? (
              <div className="p-3 small text-muted text-center">Loading...</div>
            ) : items.length === 0 ? (
              <div className="p-3 small text-muted text-center">No notifications yet.</div>
            ) : (
              items.map((note) => (
                <button
                  key={note.id}
                  type="button"
                  onClick={() => !note.is_read && handleRead(note.id)}
                  className={`list-group-item list-group-item-action text-start py-2 ${
                    note.is_read ? "" : "bg-light"
                  }`}
                >
                  <div className="d-flex justify-content-between">
                    <strong className="small">{note.title}</strong>
                    {!note.is_read && <span className="badge bg-primary">New</span>}
                  </div>
                  <div className="small text-muted">{note.body}</div>
                  <div className="text-muted" style={{ fontSize: "0.7rem" }}>
                    {note.created_at ? new Date(note.created_at).toLocaleString() : ""}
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
