
from utils.delta_reader import read_delta

tables = [
    # CRM
    "gold_crm_daily_leads",
    "gold_crm_funnel_summary",
    "gold_crm_owner_summary",
    "gold_crm_status_summary",

    # Wistia
    "gold_wistia_audience_insights",
    "gold_wistia_country_summary",
    "gold_wistia_daily_performance",
    "gold_wistia_device_summary",
    "gold_wistia_event_summary",
    "gold_wistia_kpi_summary",
    "gold_wistia_video_summary",

    # Calendly
    "gold_calendly_booking_trends",
    "gold_calendly_booking_volume",
    "gold_calendly_channel_attribution",
    "gold_calendly_cost_per_booking",
    "gold_calendly_daily_calls",
    "gold_calendly_employee_workload"
]

for table in tables:

    print("\n" + "=" * 80)
    print("TABLE:", table)
    print("=" * 80)

    try:
        df = read_delta(table)

        print("Total rows:", len(df))
        print("Columns:", df.columns.tolist())
        print("\nSample data:")
        print(df.head(3).to_string(index=False))

    except Exception as e:
        print("ERROR:", str(e))
