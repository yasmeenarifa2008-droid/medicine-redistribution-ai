import { useCallback, useEffect, useRef, useState } from "react";
import {
  createOrGetConversation,
  getConversationDetail,
  getConversations,
  getMessagingDirectory,
  markConversationRead,
  sendConversationMessage,
} from "../services/api";

function fmtTime(val) {
  if (!val) return "";
  try {
    const d = new Date(val);
    const today = new Date();
    if (d.toDateString() === today.toDateString()) {
      return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
    }
    return d.toLocaleDateString([], { month: "short", day: "numeric" });
  } catch {
    return String(val);
  }
}

function fmtFullTime(val) {
  if (!val) return "";
  try {
    return new Date(val).toLocaleString();
  } catch {
    return String(val);
  }
}

function roleBadgeClass(role) {
  const r = (role || "").toUpperCase();
  if (r === "HOSPITAL") return "bg-primary";
  if (r === "BLOOD_BANK") return "bg-danger";
  if (r === "NGO") return "bg-warning text-dark";
  return "bg-success";
}

function OrganizationMessages({ organization, initialContext, onContextConsumed }) {
  const [conversations, setConversations] = useState([]);
  const [totalUnread, setTotalUnread] = useState(0);
  const [convSearch, setConvSearch] = useState("");
  const [activeConvId, setActiveConvId] = useState(null);
  const [activeDetail, setActiveDetail] = useState(null);
  const [messageInput, setMessageInput] = useState("");
  const [showDirectory, setShowDirectory] = useState(false);
  const [dirSearch, setDirSearch] = useState("");
  const [dirRole, setDirRole] = useState("");
  const [dirOrgs, setDirOrgs] = useState([]);
  const [loadingList, setLoadingList] = useState(true);
  const [loadingThread, setLoadingThread] = useState(false);
  const [loadingDir, setLoadingDir] = useState(false);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");
  const messagesEndRef = useRef(null);

  const loadConversations = useCallback(async (searchValue) => {
    try {
      const res = await getConversations(searchValue ?? convSearch);
      setConversations(res.conversations || []);
      setTotalUnread(res.total_unread || 0);
      setError("");
    } catch (err) {
      setError(err.message);
    } finally {
      setLoadingList(false);
    }
  }, [convSearch]);

  const openConversation = useCallback(async (convId) => {
    setActiveConvId(convId);
    setLoadingThread(true);
    setError("");
    try {
      const detail = await getConversationDetail(convId);
      setActiveDetail(detail);
      if (detail.unread_count > 0) {
        await markConversationRead(convId);
        setActiveDetail((prev) => (prev ? { ...prev, unread_count: 0 } : prev));
        setConversations((prev) =>
          prev.map((c) => (c.id === convId ? { ...c, unread_count: 0 } : c))
        );
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setLoadingThread(false);
    }
  }, []);

  const loadDirectory = useCallback(async () => {
    setLoadingDir(true);
    try {
      const res = await getMessagingDirectory({
        search: dirSearch || undefined,
        role: dirRole || undefined,
      });
      setDirOrgs(res.organizations || []);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoadingDir(false);
    }
  }, [dirSearch, dirRole]);

  // Initial load + periodic polling (honest polling every 10s, NOT claiming WebSockets)
  useEffect(() => {
    let active = true;
    getConversations(convSearch)
      .then((res) => {
        if (!active) return;
        setConversations(res.conversations || []);
        setTotalUnread(res.total_unread || 0);
      })
      .catch((err) => {
        if (active) setError(err.message);
      })
      .finally(() => {
        if (active) setLoadingList(false);
      });

    const id = window.setInterval(() => {
      getConversations(convSearch)
        .then((res) => {
          if (!active) return;
          setConversations(res.conversations || []);
          setTotalUnread(res.total_unread || 0);
        })
        .catch(() => {});
    }, 10000);
    return () => {
      active = false;
      window.clearInterval(id);
    };
  }, [convSearch]);

  // Poll active conversation while open
  useEffect(() => {
    if (!activeConvId) return undefined;
    let active = true;
    const id = window.setInterval(() => {
      getConversationDetail(activeConvId)
        .then((detail) => {
          if (!active) return;
          setActiveDetail(detail);
          if (detail.unread_count > 0) {
            markConversationRead(activeConvId).catch(() => {});
          }
        })
        .catch(() => {});
    }, 10000);
    return () => {
      active = false;
      window.clearInterval(id);
    };
  }, [activeConvId]);

  // Handle deep-link from Redistribution, Oxygen Exchange, or Organizations directory
  useEffect(() => {
    if (!initialContext?.recipientOrgId) return;
    let active = true;
    createOrGetConversation({
      recipient_organization_id: initialContext.recipientOrgId,
      linked_entity_type: initialContext.linkedEntityType || null,
      linked_entity_id: initialContext.linkedEntityId || null,
    })
      .then(async (conv) => {
        if (!active) return;
        await loadConversations("");
        await openConversation(conv.id);
        setShowDirectory(false);
      })
      .catch((err) => {
        if (active) setError(err.message);
      })
      .finally(() => {
        if (active && onContextConsumed) onContextConsumed();
      });
    return () => {
      active = false;
    };
  }, [initialContext, loadConversations, openConversation, onContextConsumed]);

  useEffect(() => {
    if (!showDirectory) return;
    let active = true;
    getMessagingDirectory({
      search: dirSearch || undefined,
      role: dirRole || undefined,
    })
      .then((res) => {
        if (active) setDirOrgs(res.organizations || []);
      })
      .catch((err) => {
        if (active) setError(err.message);
      })
      .finally(() => {
        if (active) setLoadingDir(false);
      });
    return () => {
      active = false;
    };
  }, [showDirectory, dirSearch, dirRole]);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [activeDetail?.messages?.length]);

  const handleStartConversation = async (org) => {
    setError("");
    try {
      const conv = await createOrGetConversation({
        recipient_organization_id: org.id,
      });
      setShowDirectory(false);
      await loadConversations("");
      await openConversation(conv.id);
    } catch (err) {
      setError(err.message);
    }
  };

  const handleSend = async (e) => {
    e.preventDefault();
    const trimmed = messageInput.trim();
    if (!trimmed || !activeConvId || sending) return;
    setSending(true);
    setError("");
    try {
      const sent = await sendConversationMessage(activeConvId, trimmed);
      setMessageInput("");
      setActiveDetail((prev) =>
        prev ? { ...prev, messages: [...(prev.messages || []), sent] } : prev
      );
      await loadConversations();
    } catch (err) {
      setError(err.message);
    } finally {
      setSending(false);
    }
  };

  return (
    <div className="reports-page">
      <div className="page-heading">
        <div>
          <h2>
            Organization Messages{" "}
            {totalUnread > 0 && (
              <span className="badge bg-danger rounded-pill fs-6 ms-1">
                {totalUnread} unread
              </span>
            )}
          </h2>
          <p>
            Direct and request-linked coordination messaging between authorized organizations.
            Refreshes every 10 seconds via polling (no private contact details exposed in directory).
          </p>
        </div>
        <button
          type="button"
          className="btn btn-success btn-sm"
          onClick={() => {
            setShowDirectory((v) => !v);
            setError("");
          }}
        >
          {showDirectory ? "Back to Conversations" : "+ New Conversation"}
        </button>
      </div>

      {error && (
        <div className="alert alert-danger py-2 small" role="alert">
          {error}
        </div>
      )}

      <div
        className="card shadow-sm overflow-hidden"
        style={{ minHeight: "560px" }}
      >
        <div className="row g-0" style={{ minHeight: "560px" }}>
          {/* Left Pane: Conversation List OR Searchable Directory */}
          <div
            className="col-md-4 border-end d-flex flex-column bg-white"
            style={{ maxHeight: "640px" }}
          >
            {showDirectory ? (
              <>
                <div className="p-2 border-bottom bg-light">
                  <strong className="small d-block mb-2">
                    Find Organization to Message
                  </strong>
                  <input
                    type="search"
                    className="form-control form-control-sm mb-2"
                    placeholder="Search name or city..."
                    value={dirSearch}
                    onChange={(e) => setDirSearch(e.target.value)}
                  />
                  <div className="d-flex gap-1">
                    <select
                      className="form-select form-select-sm"
                      value={dirRole}
                      onChange={(e) => setDirRole(e.target.value)}
                    >
                      <option value="">All roles</option>
                      <option value="PHARMACY">Pharmacy</option>
                      <option value="HOSPITAL">Hospital</option>
                      <option value="BLOOD_BANK">Blood Bank</option>
                      <option value="NGO">NGO</option>
                    </select>
                    <button
                      type="button"
                      className="btn btn-sm btn-outline-secondary"
                      onClick={loadDirectory}
                    >
                      Search
                    </button>
                  </div>
                </div>
                <div className="overflow-auto flex-grow-1">
                  {loadingDir ? (
                    <div className="p-3 small text-muted text-center">
                      Loading directory...
                    </div>
                  ) : dirOrgs.length === 0 ? (
                    <div className="p-3 small text-muted text-center">
                      No matching organizations found.
                    </div>
                  ) : (
                    dirOrgs.map((org) => (
                      <div
                        key={org.id}
                        className="p-3 border-bottom d-flex justify-content-between align-items-start gap-2"
                      >
                        <div>
                          <div className="fw-semibold small">{org.name}</div>
                          <div className="d-flex flex-wrap gap-1 mt-1">
                            <span className={`badge ${roleBadgeClass(org.role)}`} style={{ fontSize: "0.68rem" }}>
                              {org.role}
                            </span>
                            <span
                              className={`badge ${org.is_verified ? "bg-success-subtle text-success border border-success-subtle" : "bg-warning-subtle text-dark border"}`}
                              style={{ fontSize: "0.68rem" }}
                            >
                              {org.is_verified ? "Verified" : "Unverified"}
                            </span>
                          </div>
                          <div className="text-muted mt-1" style={{ fontSize: "0.75rem" }}>
                            {org.city || org.location || "Location not specified"}
                          </div>
                        </div>
                        <button
                          type="button"
                          className="btn btn-sm btn-outline-success py-0"
                          onClick={() => handleStartConversation(org)}
                        >
                          Chat
                        </button>
                      </div>
                    ))
                  )}
                </div>
              </>
            ) : (
              <>
                <div className="p-2 border-bottom bg-light">
                  <input
                    type="search"
                    className="form-control form-control-sm"
                    placeholder="Search conversations..."
                    value={convSearch}
                    onChange={(e) => setConvSearch(e.target.value)}
                  />
                </div>
                <div className="overflow-auto flex-grow-1">
                  {loadingList ? (
                    <div className="p-3 small text-muted text-center">
                      Loading conversations...
                    </div>
                  ) : conversations.length === 0 ? (
                    <div className="p-4 small text-muted text-center">
                      <p className="mb-2">No conversations yet.</p>
                      <button
                        type="button"
                        className="btn btn-sm btn-outline-success"
                        onClick={() => setShowDirectory(true)}
                      >
                        Start a conversation
                      </button>
                    </div>
                  ) : (
                    conversations.map((c) => {
                      const isActive = c.id === activeConvId;
                      return (
                        <button
                          key={c.id}
                          type="button"
                          onClick={() => openConversation(c.id)}
                          className={`w-100 text-start p-3 border-0 border-bottom ${
                            isActive ? "bg-success-subtle" : "bg-white"
                          }`}
                          style={{ cursor: "pointer" }}
                        >
                          <div className="d-flex justify-content-between align-items-center gap-2">
                            <strong className="small text-truncate">
                              {c.partner?.name || "Organization"}
                            </strong>
                            <span className="text-muted" style={{ fontSize: "0.7rem", whiteSpace: "nowrap" }}>
                              {fmtTime(c.last_message_at || c.created_at)}
                            </span>
                          </div>
                          <div className="d-flex align-items-center gap-1 mt-1">
                            <span className={`badge ${roleBadgeClass(c.partner?.role)}`} style={{ fontSize: "0.62rem" }}>
                              {c.partner?.role}
                            </span>
                            {!c.partner?.is_verified && (
                              <span className="badge bg-warning text-dark" style={{ fontSize: "0.62rem" }}>
                                Unverified
                              </span>
                            )}
                            {c.linked_summary && (
                              <span className="badge bg-light text-dark border" style={{ fontSize: "0.62rem" }}>
                                {c.linked_summary.label}
                              </span>
                            )}
                          </div>
                          <div className="d-flex justify-content-between align-items-center gap-2 mt-1">
                            <span className="small text-muted text-truncate">
                              {c.last_message_preview || "No messages yet — say hello"}
                            </span>
                            {c.unread_count > 0 && (
                              <span className="badge bg-success rounded-pill" style={{ fontSize: "0.68rem" }}>
                                {c.unread_count}
                              </span>
                            )}
                          </div>
                        </button>
                      );
                    })
                  )}
                </div>
              </>
            )}
          </div>

          {/* Right Pane: Active Message Thread */}
          <div
            className="col-md-8 d-flex flex-column bg-light"
            style={{ maxHeight: "640px" }}
          >
            {!activeConvId ? (
              <div className="flex-grow-1 d-flex flex-column justify-content-center align-items-center text-muted p-4 text-center">
                <div style={{ fontSize: "2.2rem" }} aria-hidden="true">💬</div>
                <h5 className="mt-2 mb-1">MedConnect Organization Messages</h5>
                <p className="small mb-0" style={{ maxWidth: "380px" }}>
                  Select a conversation on the left, click <strong>+ New Conversation</strong>, or
                  open a chat directly from a redistribution request, offer, or oxygen transfer.
                </p>
              </div>
            ) : loadingThread && !activeDetail ? (
              <div className="flex-grow-1 d-flex justify-content-center align-items-center text-muted small">
                Loading messages...
              </div>
            ) : (
              <>
                <div className="p-3 border-bottom bg-white d-flex justify-content-between align-items-center flex-wrap gap-2">
                  <div>
                    <div className="d-flex align-items-center gap-2">
                      <strong>{activeDetail?.partner?.name || "Organization"}</strong>
                      {activeDetail?.partner?.role && (
                        <span className={`badge ${roleBadgeClass(activeDetail.partner.role)}`}>
                          {activeDetail.partner.role}
                        </span>
                      )}
                      {activeDetail?.partner && (
                        <span
                          className={`badge ${activeDetail.partner.is_verified ? "bg-success-subtle text-success border border-success-subtle" : "bg-warning text-dark"}`}
                        >
                          {activeDetail.partner.is_verified ? "Verified Partner" : "Unverified"}
                        </span>
                      )}
                    </div>
                    {activeDetail?.partner?.city && (
                      <div className="small text-muted">{activeDetail.partner.city}</div>
                    )}
                  </div>
                  <button
                    type="button"
                    className="btn btn-sm btn-outline-secondary"
                    onClick={() => openConversation(activeConvId)}
                  >
                    Refresh
                  </button>
                </div>

                {activeDetail?.linked_summary && (
                  <div className="px-3 py-2 bg-info-subtle border-bottom small">
                    <strong>Linked: {activeDetail.linked_summary.label}</strong>{" "}
                    {activeDetail.linked_summary.medicine_name && (
                      <span>
                        · {activeDetail.linked_summary.medicine_name} (
                        {activeDetail.linked_summary.requested_quantity} units)
                      </span>
                    )}
                    {activeDetail.linked_summary.cylinder_capacity && (
                      <span>
                        · {activeDetail.linked_summary.cylinder_capacity}{" "}
                        {activeDetail.linked_summary.fill_requirement} (
                        {activeDetail.linked_summary.required_quantity} cylinders)
                      </span>
                    )}
                    <span className="badge bg-dark ms-2">
                      {activeDetail.linked_summary.status}
                    </span>
                  </div>
                )}

                <div className="flex-grow-1 overflow-auto p-3">
                  {(activeDetail?.messages || []).length === 0 ? (
                    <div className="text-center text-muted small py-4">
                      No messages in this conversation yet. Messages are immutable once sent.
                    </div>
                  ) : (
                    activeDetail.messages.map((m) => {
                      const mine = m.is_mine || m.sender_organization_id === organization?.id;
                      return (
                        <div
                          key={m.id}
                          className={`d-flex flex-column mb-2 ${mine ? "align-items-end" : "align-items-start"}`}
                        >
                          <div
                            className={`px-3 py-2 rounded-3 shadow-sm small ${
                              mine
                                ? "bg-success text-white"
                                : "bg-white border text-dark"
                            }`}
                            style={{ maxWidth: "78%", whiteSpace: "pre-wrap", wordBreak: "break-word" }}
                          >
                            {!mine && (
                              <div className="fw-semibold mb-1" style={{ fontSize: "0.72rem", color: "#0f766e" }}>
                                {m.sender_name}
                              </div>
                            )}
                            <div>{m.body}</div>
                            <div
                              className={`text-end mt-1 ${mine ? "text-white-50" : "text-muted"}`}
                              style={{ fontSize: "0.66rem" }}
                            >
                              {fmtFullTime(m.created_at)}
                              {mine && (
                                <span className="ms-1" title={m.is_read_by_partner ? "Read" : "Sent"}>
                                  {m.is_read_by_partner ? "✓✓" : "✓"}
                                </span>
                              )}
                            </div>
                          </div>
                        </div>
                      );
                    })
                  )}
                  <div ref={messagesEndRef} />
                </div>

                <form
                  className="p-2 border-top bg-white d-flex gap-2 align-items-center"
                  onSubmit={handleSend}
                >
                  <input
                    type="text"
                    className="form-control form-control-sm"
                    placeholder="Type a coordination message (do not include patient identifiers)..."
                    value={messageInput}
                    onChange={(e) => setMessageInput(e.target.value)}
                    maxLength={2000}
                    disabled={sending}
                  />
                  <span className="text-muted small" style={{ whiteSpace: "nowrap", fontSize: "0.7rem" }}>
                    {messageInput.length}/2000
                  </span>
                  <button
                    type="submit"
                    className="btn btn-sm btn-success"
                    disabled={sending || !messageInput.trim()}
                  >
                    {sending ? "Sending..." : "Send"}
                  </button>
                </form>
              </>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

export default OrganizationMessages;
