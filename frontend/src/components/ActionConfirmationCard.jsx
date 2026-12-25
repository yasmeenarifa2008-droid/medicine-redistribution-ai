function ActionConfirmationCard({
  title,
  subtitle,
  details = [],
  primaryActionLabel,
  onPrimaryAction,
  secondaryActionLabel,
  onSecondaryAction,
  onDismiss,
}) {
  return (
    <div className="mc-confirm-card" role="status" aria-live="polite">
      <div className="mc-confirm-header">
        <div className="d-flex gap-3 align-items-start">
          <span className="mc-confirm-icon" aria-hidden="true">✓</span>
          <div>
            <h5 className="mb-1 fw-bold" style={{ color: "#115e59" }}>{title}</h5>
            {subtitle && <p className="small text-muted mb-0">{subtitle}</p>}
          </div>
        </div>
        {onDismiss && (
          <button
            type="button"
            className="btn-close btn-sm"
            aria-label="Dismiss confirmation"
            onClick={onDismiss}
          />
        )}
      </div>

      {details.length > 0 && (
        <div className="mc-confirm-grid">
          {details.map((item) => (
            <div className="mc-confirm-item" key={item.label}>
              <small>{item.label}</small>
              <strong>{item.value ?? "—"}</strong>
            </div>
          ))}
        </div>
      )}

      {(primaryActionLabel || secondaryActionLabel) && (
        <div className="d-flex flex-wrap gap-2 mt-3">
          {primaryActionLabel && (
            <button type="button" className="btn btn-sm btn-success" onClick={onPrimaryAction}>
              {primaryActionLabel}
            </button>
          )}
          {secondaryActionLabel && (
            <button type="button" className="btn btn-sm btn-outline-secondary" onClick={onSecondaryAction}>
              {secondaryActionLabel}
            </button>
          )}
        </div>
      )}
    </div>
  );
}

export default ActionConfirmationCard;
