
def forecast_demand(records, forecast_days=30):
    """
    Simple transparent baseline forecast.

    Uses the average daily consumption from the
    available historical records.

    This is a prototype estimate, not a guarantee
    of future demand.
    """

    if not records:
        return {
            "average_daily_demand": 0,
            "forecast_days": forecast_days,
            "predicted_demand": 0,
            "historical_days": 0,
            "method": "historical_calendar_day_average",
            "limitations": (
                "A transparent historical baseline; it does not model "
                "seasonality, trends, stockouts, or future events."
            )
        }

    dates = [record.consumption_date for record in records]
    historical_days = max(1, (max(dates) - min(dates)).days + 1)
    total_quantity = sum(record.quantity_used for record in records)
    average_daily = total_quantity / historical_days

    predicted = round(average_daily * forecast_days)

    return {
        "average_daily_demand": round(average_daily, 2),
        "forecast_days": forecast_days,
        "predicted_demand": predicted,
        "historical_days": historical_days,
        "method": "historical_calendar_day_average",
        "limitations": (
            "A transparent historical baseline; it does not model "
            "seasonality, trends, stockouts, or future events."
        )
    }
