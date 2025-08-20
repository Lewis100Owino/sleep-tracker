import flet as ft
import sqlite3
from datetime import datetime, date, timedelta
from typing import List, Optional, Tuple

DATE_FMT = "%Y-%m-%d"
TIME_FMT = "%H:%M"

# ------------------------------
# Database Layer
# ------------------------------

def init_db(db_path):
    with sqlite3.connect(db_path) as conn:
        c = conn.cursor()
        c.execute(
            """
            CREATE TABLE IF NOT EXISTS sleep_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                day TEXT UNIQUE NOT NULL,
                sleep_time TEXT NOT NULL,
                wake_time TEXT NOT NULL,
                duration_minutes INTEGER NOT NULL,
                ontime_sleep INTEGER NOT NULL,
                ontime_wake INTEGER NOT NULL,
                quality INTEGER DEFAULT 0,
                dream_description TEXT
            )
            """
        )
        c.execute("CREATE INDEX IF NOT EXISTS idx_day ON sleep_logs (day)")
        c.execute(
            """
            CREATE TABLE IF NOT EXISTS settings (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                target_sleep TEXT NOT NULL DEFAULT '23:00',
                target_wake TEXT NOT NULL DEFAULT '06:00',
                tolerance_minutes INTEGER NOT NULL DEFAULT 15,
                min_sleep_minutes INTEGER NOT NULL DEFAULT 420,
                theme TEXT DEFAULT 'dark'
            )
            """
        )
        c.execute("INSERT OR IGNORE INTO settings (id) VALUES (1)")
        c.execute(
            """
            CREATE TABLE IF NOT EXISTS achievements (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                description TEXT,
                earned_date TEXT NOT NULL
            )
            """
        )
        conn.commit()

def get_settings(db_path):
    with sqlite3.connect(db_path) as conn:
        c = conn.cursor()
        c.execute(
            "SELECT target_sleep, target_wake, tolerance_minutes, min_sleep_minutes, theme FROM settings WHERE id = 1")
        row = c.fetchone()
        return {
            "target_sleep": row[0],
            "target_wake": row[1],
            "tolerance": int(row[2]),
            "min_sleep": int(row[3]),
            "theme": row[4],
        }

def update_settings(db_path, target_sleep: str, target_wake: str, tolerance: int, min_sleep: int, theme: str):
    with sqlite3.connect(db_path) as conn:
        c = conn.cursor()
        c.execute(
            "UPDATE settings SET target_sleep=?, target_wake=?, tolerance_minutes=?, min_sleep_minutes=?, theme=? WHERE id=1",
            (target_sleep, target_wake, tolerance, min_sleep, theme),
        )
        conn.commit()

def compute_duration_minutes(sleep_t: str, wake_t: str) -> int:
    st = datetime.strptime(sleep_t, TIME_FMT)
    wt = datetime.strptime(wake_t, TIME_FMT)
    if wt <= st:
        wt = wt + timedelta(days=1)
    return int((wt - st).total_seconds() // 60)

def is_ontime(sleep_t: str, wake_t: str, settings: dict) -> Tuple[bool, bool]:
    target_sleep = datetime.strptime(settings["target_sleep"], TIME_FMT)
    target_wake = datetime.strptime(settings["target_wake"], TIME_FMT)
    tol = timedelta(minutes=settings["tolerance"])

    st = datetime.strptime(sleep_t, TIME_FMT)
    wt = datetime.strptime(wake_t, TIME_FMT)
    if wt <= st:
        wt = wt + timedelta(days=1)

    on_sleep = st <= (target_sleep + tol)
    target_wake_dt = target_wake
    if target_wake <= target_sleep:
        target_wake_dt = target_wake + timedelta(days=1)
    on_wake = wt >= (target_wake_dt - tol)
    return on_sleep, on_wake

def upsert_sleep_log(db_path, day_str: str, sleep_t: str, wake_t: str, settings: dict, quality: int = 0, dream_description: Optional[str] = None):
    dur = compute_duration_minutes(sleep_t, wake_t)
    on_sleep, on_wake = is_ontime(sleep_t, wake_t, settings)
    with sqlite3.connect(db_path) as conn:
        c = conn.cursor()
        c.execute(
            """
            INSERT INTO sleep_logs (day, sleep_time, wake_time, duration_minutes, ontime_sleep, ontime_wake, quality, dream_description)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(day) DO UPDATE SET
              sleep_time=excluded.sleep_time,
              wake_time=excluded.wake_time,
              duration_minutes=excluded.duration_minutes,
              ontime_sleep=excluded.ontime_sleep,
              ontime_wake=excluded.ontime_wake,
              quality=excluded.quality,
              dream_description=excluded.dream_description
            """,
            (day_str, sleep_t, wake_t, dur, 1 if on_sleep else 0, 1 if on_wake else 0, quality, dream_description),
        )
        conn.commit()

def fetch_logs(db_path, limit: Optional[int] = None) -> List[tuple]:
    with sqlite3.connect(db_path) as conn:
        c = conn.cursor()
        q = "SELECT day, sleep_time, wake_time, duration_minutes, ontime_sleep, ontime_wake, quality, dream_description FROM sleep_logs ORDER BY day ASC"
        if limit:
            q += f" LIMIT {int(limit)}"
        c.execute(q)
        return c.fetchall()

def delete_log(db_path, day_str: str):
    with sqlite3.connect(db_path) as conn:
        c = conn.cursor()
        c.execute("DELETE FROM sleep_logs WHERE day=?", (day_str,))
        conn.commit()

def streaks(db_path) -> Tuple[int, int, int, int]:
    rows = fetch_logs(db_path)
    if not rows:
        return 0, 0, 0, 0
    days = [datetime.strptime(r[0], DATE_FMT).date() for r in rows]
    on_sleep_flags = {datetime.strptime(r[0], DATE_FMT).date(): bool(r[4]) for r in rows}
    on_wake_flags = {datetime.strptime(r[0], DATE_FMT).date(): bool(r[5]) for r in rows}

    cur_sleep = cur_wake = 0
    best_sleep = best_wake = 0
    prev_day = None
    for d in days:
        if prev_day and (d - prev_day).days > 1:
            cur_sleep = 0
            cur_wake = 0
        if on_sleep_flags.get(d, False):
            cur_sleep += 1
        else:
            cur_sleep = 0
        if on_wake_flags.get(d, False):
            cur_wake += 1
        else:
            cur_wake = 0
        best_sleep = max(best_sleep, cur_sleep)
        best_wake = max(best_wake, cur_wake)
        prev_day = d
    return cur_sleep, best_sleep, cur_wake, best_wake

def minutes_to_hhmm(mins: int) -> str:
    h = mins // 60
    m = mins % 60
    return f"{h:02d}:{m:02d}"


sleep_g = ft.LinearGradient(
    begin=ft.alignment.top_left,
    end=ft.alignment.bottom_right,
    colors=[
        ft.Colors.PURPLE,
        ft.Colors.BLUE_800,
        ft.Colors.INDIGO_800,
    ],
    stops=[0.0, 0.5, 1.0],
)


class SleepTrackerApp:
    def __init__(self, page: ft.Page, db_path: str = "sleep_tracker.db"):
        self.page = page
        self.db_path = db_path
        init_db(self.db_path)
        self.settings = get_settings(self.db_path)
        self.page.theme_mode = ft.ThemeMode.DARK if self.settings["theme"] == 'dark' else ft.ThemeMode.LIGHT

        # Stats Cards
        self.sleep_streak_value = ft.Text("0", size=20, weight=ft.FontWeight.BOLD)
        self.sleep_best_value = ft.Text("0", size=20, weight=ft.FontWeight.BOLD)
        self.wake_streak_value = ft.Text("0", size=20, weight=ft.FontWeight.BOLD)
        self.wake_best_value = ft.Text("0", size=20, weight=ft.FontWeight.BOLD)
        self.avg_duration_value = ft.Text("0h 0m", size=20, weight=ft.FontWeight.BOLD)
        self.sleep_debt_value = ft.Text("0h 0m", size=20, weight=ft.FontWeight.BOLD)

        # Log Table
        self.table = ft.DataTable(
            border=ft.border.all(1, ft.Colors.WHITE12),
            border_radius=16,
            vertical_lines=ft.BorderSide(0, ft.Colors.TRANSPARENT),
            heading_row_height=36,
            data_row_min_height=40,
            columns=[
                ft.DataColumn(ft.Text("Day")),
                ft.DataColumn(ft.Text("Sleep")),
                ft.DataColumn(ft.Text("Wake")),
                ft.DataColumn(ft.Text("Duration")),
                ft.DataColumn(ft.Text("On-time Sleep")),
                ft.DataColumn(ft.Text("On-time Wake")),
                ft.DataColumn(ft.Text("Quality")),
                ft.DataColumn(ft.Text("Dream")),
                ft.DataColumn(ft.Text("Actions")),
            ],
            rows=[],
        )

        # Charts
        self.duration_card = ft.Container()
        self.bedtime_card = ft.Container()
        self.pie_card = ft.Container()

        # Forms
        self.day_picker = ft.DatePicker(on_change=self.on_day_change)
        self.sleep_picker = ft.TimePicker(on_change=self.on_sleep_change)
        self.wake_picker = ft.TimePicker(on_change=self.on_wake_change)
        self.page.overlay.extend([self.day_picker, self.sleep_picker, self.wake_picker])

        self.day_field = ft.TextField(label="Day", read_only=True, width=180, prefix_icon=ft.Icons.CALENDAR_MONTH)
        self.sleep_field = ft.TextField(label="Sleep time (HH:MM)", width=160, prefix_icon=ft.Icons.NIGHTLIGHT_OUTLINED)
        self.wake_field = ft.TextField(label="Wake time (HH:MM)", width=160, prefix_icon=ft.Icons.WB_SUNNY_OUTLINED)
        self.quality_dropdown = ft.Dropdown(
            label="Sleep Quality (1-5)",
            options=[ft.dropdown.Option(str(i)) for i in range(1, 6)],
            value="3",
            width=160
        )
        self.dream_field = ft.TextField(
            label="Dream Description (optional)",
            multiline=True,
            max_lines=3,
            width=320,
            prefix_icon=ft.Icons.CLOUD,
            hint_text="Describe any dreams you had"
        )

        self.day_btn = ft.ElevatedButton("Pick date", icon=ft.Icons.CALENDAR_TODAY, on_click=self.pick_day)
        self.sleep_btn = ft.ElevatedButton("Pick sleep", icon=ft.Icons.BEDTIME, on_click=self.pick_sleep)
        self.wake_btn = ft.ElevatedButton("Pick wake", icon=ft.Icons.ALARM, on_click=self.pick_wake)

        self.save_btn = ft.FilledButton("Save", icon=ft.Icons.SAVE, on_click=self.save_log)
        self.clear_btn = ft.OutlinedButton("Reset", icon=ft.Icons.RESTART_ALT, on_click=self.clear_form)

        # Default current date/time
        self.set_defaults_today()

        # Settings form
        self.target_sleep_field = ft.TextField(label="Target sleep (HH:MM)", value=self.settings["target_sleep"],
                                              width=180, prefix_icon=ft.Icons.BEDTIME)
        self.target_wake_field = ft.TextField(label="Target wake (HH:MM)", value=self.settings["target_wake"],
                                              width=180, prefix_icon=ft.Icons.ALARM)
        self.tolerance_field = ft.TextField(label="Tolerance (min)", value=str(self.settings["tolerance"]),
                                           width=180, prefix_icon=ft.Icons.HOURGLASS_BOTTOM)
        self.min_sleep_field = ft.TextField(label="Min sleep (min)", value=str(self.settings["min_sleep"]),
                                           width=180, prefix_icon=ft.Icons.MODE_NIGHT_ROUNDED)
        self.theme_switch = ft.Switch(label="Dark Theme", value=(self.settings["theme"] == 'dark'))

        self.settings_save_btn = ft.FilledTonalButton("Save Settings", icon=ft.Icons.SAVE, on_click=self.save_settings)

        # Build views
        self.dashboard = self.build_dashboard()
        self.log_form = self.build_log_form()
        self.analytics_view = self.build_analytics_view()
        self.settings_view = self.build_settings_view()

        # Navigation Tabs
        self.content = ft.Tabs(
            selected_index=0,
            tabs=[
                ft.Tab(text="Dashboard", icon=ft.Icons.DASHBOARD_OUTLINED, content=self.dashboard),
                ft.Tab(text="Log", icon=ft.Icons.ADD_ALARM, content=self.log_form),
                ft.Tab(text="Analytics", icon=ft.Icons.INSIGHTS_OUTLINED, content=self.analytics_view),
                ft.Tab(text="Settings", icon=ft.Icons.SETTINGS_OUTLINED, content=self.settings_view),
            ],
            indicator_color=ft.Colors.PURPLE_ACCENT,
            label_color=ft.Colors.WHITE,
            unselected_label_color=ft.Colors.BLUE_GREY_200,
            animation_duration=300,
            overlay_color=ft.Colors.WHITE24,
        )

    def initialize_ui(self):
        """Call this after adding content to the page to refresh UI elements."""
        self.refresh_all()
        if not fetch_logs(self.db_path):
            self.show_onboarding()

    def show_onboarding(self):
        dlg = ft.AlertDialog(
            title=ft.Text("Welcome to Sleep Tracker"),
            content=ft.Text(
                "Track your sleep habits and dreams. Log sleep times, view analytics, and earn badges for consistency!"),
            actions=[ft.TextButton("OK", on_click=lambda e: self.close_dialog())]
        )
        self.page.dialog = dlg
        dlg.open = True
        self.page.update()

    def close_dialog(self):
        if hasattr(self, "dlg") and self.dlg:
            self.dlg.open = False
            self.page.update()

    def show_dream_dialog(self, dream_text: str):
        """Show a dialog with the full dream description."""
        dlg = ft.AlertDialog(
            title=ft.Text("Dream Description"),
            content=ft.Text(dream_text if dream_text else "No dream recorded"),
            actions=[ft.TextButton("Close", on_click=lambda e: self.close_dialog())]
        )
        self.page.dialog = dlg
        dlg.open = True
        self.page.update()

    def stat_card(self, title: str, value_control: ft.Control, icon_name, tooltip: str = ""):
        return ft.Container(
            bgcolor=ft.Colors.WHITE10,
            border_radius=16,
            padding=15,
            content=ft.Row(
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    ft.Column(
                        spacing=6,
                        controls=[
                            ft.Text(title, size=12, color=ft.Colors.BLUE_GREY_100),
                            value_control,
                        ],
                    ),
                    ft.Icon(name=icon_name, size=30, color=ft.Colors.PURPLE_ACCENT),
                ],
            ),
            tooltip=tooltip,
            col={"xs": 12, "sm": 6, "md": 4},
        )

    def build_duration_line(self, entries: List[tuple]):
        if not entries:
            return ft.Container(height=200, content=ft.Text("No data yet.", color=ft.Colors.BLUE_GREY_100))
        spots = []
        idx = 0
        for d, _, _, dur, *_ in entries[-14:]:
            spots.append(ft.LineChartDataPoint(idx, dur / 60.0))
            idx += 1
        return ft.LineChart(
            data_series=[
                ft.LineChartData(
                    data_points=spots,
                    color=ft.Colors.PURPLE_ACCENT,
                    stroke_width=2,
                    curved=True,
                    gradient=ft.LinearGradient(colors=[ft.Colors.PURPLE_400, ft.Colors.INDIGO_400]),
                )
            ],
            border=ft.border.all(1, ft.Colors.WHITE12),
            tooltip_bgcolor=ft.Colors.BLACK87,
            min_y=0,
            max_y=max(9, int(max([dp.y for dp in spots]) + 1)),
            height=200,
            interactive=True,
        )

    def build_bedtime_bar(self, entries: List[tuple], target_sleep_str: str):
        if not entries:
            return ft.Container(height=200, content=ft.Text("No data yet.", color=ft.Colors.BLUE_GREY_100))
        target = datetime.strptime(target_sleep_str, TIME_FMT)
        bar_groups = []
        idx = 0
        for d, st, *_ in entries[-14:]:
            st_dt = datetime.strptime(st, TIME_FMT)
            delta_min = int((st_dt - target).total_seconds() // 60)
            bar_groups.append(
                ft.BarChartGroup(
                    x=idx,
                    bar_rods=[
                        ft.BarChartRod(
                            from_y=0,
                            to_y=delta_min,
                            width=12,
                            color=ft.Colors.AMBER_ACCENT if delta_min > 0 else ft.Colors.LIGHT_GREEN_ACCENT,
                            border_radius=8,
                            tooltip=f"{d}: {delta_min:+d} min",
                        )
                    ],
                )
            )
            idx += 1
        return ft.BarChart(
            bar_groups=bar_groups,
            border=ft.border.all(1, ft.Colors.WHITE12),
            height=200,
            interactive=True,
            horizontal_grid_lines=ft.ChartGridLines(color=ft.Colors.WHITE10),
        )

    def build_pie_on_time(self, entries: List[tuple]):
        if not entries:
            return ft.Container(height=200, content=ft.Text("No data yet.", color=ft.Colors.BLUE_GREY_100))
        s_ok = sum(1 for r in entries if r[4])
        w_ok = sum(1 for r in entries if r[5])
        total = max(1, len(entries))
        return ft.PieChart(
            sections=[
                ft.PieChartSection(value=s_ok, title=f"Sleep\n{int(100 * s_ok / total)}%", radius=60,
                                  color=ft.Colors.LIGHT_GREEN_ACCENT),
                ft.PieChartSection(value=w_ok, title=f"Wake\n{int(100 * w_ok / total)}%", radius=60,
                                  color=ft.Colors.CYAN_ACCENT),
                ft.PieChartSection(value=(total - s_ok), title="", radius=40, color=ft.Colors.RED_ACCENT,
                                  title_style=ft.TextStyle(size=1)),
                ft.PieChartSection(value=(total - w_ok), title="", radius=40, color=ft.Colors.DEEP_ORANGE_ACCENT,
                                  title_style=ft.TextStyle(size=1)),
            ],
            center_space_radius=20,
            height=200,
        )

    def pick_day(self, e):
        self.day_picker.open = True
        self.day_picker.update()

    def pick_sleep(self, e):
        self.sleep_picker.open = True
        self.sleep_picker.update()

    def pick_wake(self, e):
        self.wake_picker.open = True
        self.wake_picker.update()

    def on_day_change(self, e):
        if self.day_picker.value:
            self.day_field.value = self.day_picker.value.strftime(DATE_FMT)
            self.page.update()

    def on_sleep_change(self, e):
        if self.sleep_picker.value:
            self.sleep_field.value = self.sleep_picker.value.strftime(TIME_FMT)
            self.page.update()

    def on_wake_change(self, e):
        if self.wake_picker.value:
            self.wake_field.value = self.wake_picker.value.strftime(TIME_FMT)
            self.page.update()

    def set_defaults_today(self, e=None):
        today = date.today()
        self.day_field.value = today.strftime(DATE_FMT)
        self.sleep_field.value = self.settings["target_sleep"]
        self.wake_field.value = self.settings["target_wake"]
        self.quality_dropdown.value = "3"
        self.dream_field.value = ""
        self.page.update()

    def save_log(self, e):
        try:
            d = self.day_field.value.strip()
            st = self.sleep_field.value.strip()
            wt = self.wake_field.value.strip()
            qual = int(self.quality_dropdown.value)
            dream = self.dream_field.value.strip() if self.dream_field.value.strip() else None
            day_dt = datetime.strptime(d, DATE_FMT)
            sleep_dt = datetime.strptime(st, TIME_FMT)
            wake_dt = datetime.strptime(wt, TIME_FMT)
            if qual < 1 or qual > 5:
                raise ValueError("Quality must be between 1 and 5")
            if wake_dt <= sleep_dt:
                wake_dt += timedelta(days=1)
            if (wake_dt - sleep_dt).total_seconds() / 3600 < 1:
                raise ValueError("Sleep duration too short")
            upsert_sleep_log(self.db_path, d, st, wt, get_settings(self.db_path), qual, dream)
            self.refresh_all()
            self.page.snack_bar = ft.SnackBar(ft.Text("Saved!"), bgcolor=ft.Colors.GREEN_700)
            self.page.snack_bar.open = True
            self.page.update()
        except ValueError as ve:
            self.page.snack_bar = ft.SnackBar(ft.Text(f"Validation Error: {ve}"), bgcolor=ft.Colors.RED_700)
            self.page.snack_bar.open = True
            self.page.update()
        except Exception as ex:
            self.page.snack_bar = ft.SnackBar(ft.Text(f"Error: {ex}"), bgcolor=ft.Colors.RED_700)
            self.page.snack_bar.open = True
            self.page.update()

    def clear_form(self, e):
        self.set_defaults_today()

    def save_settings(self, e):
        try:
            ts = self.target_sleep_field.value.strip()
            tw = self.target_wake_field.value.strip()
            tol = int(self.tolerance_field.value.strip())
            minsl = int(self.min_sleep_field.value.strip())
            theme = 'dark' if self.theme_switch.value else 'light'
            datetime.strptime(ts, TIME_FMT)
            datetime.strptime(tw, TIME_FMT)
            if tol < 0 or minsl < 0:
                raise ValueError("Tolerance and min sleep must be non-negative")
            update_settings(self.db_path, ts, tw, tol, minsl, theme)
            self.settings = get_settings(self.db_path)
            self.page.theme_mode = ft.ThemeMode.DARK if theme == 'dark' else ft.ThemeMode.LIGHT
            self.page.snack_bar = ft.SnackBar(ft.Text("Settings updated"), bgcolor=ft.Colors.INDIGO_700)
            self.page.snack_bar.open = True
            self.refresh_all()
            self.page.update()
        except ValueError as ve:
            self.page.snack_bar = ft.SnackBar(ft.Text(f"Validation Error: {ve}"), bgcolor=ft.Colors.RED_700)
            self.page.snack_bar.open = True
            self.page.update()
        except Exception as ex:
            self.page.snack_bar = ft.SnackBar(ft.Text(f"Error: {ex}"), bgcolor=ft.Colors.RED_700)
            self.page.snack_bar.open = True
            self.page.update()

    def award_badge(self, name: str, description: str):
        with sqlite3.connect(self.db_path) as conn:
            c = conn.cursor()
            c.execute(
                "INSERT OR IGNORE INTO achievements (name, description, earned_date) VALUES (?, ?, ?)",
                (name, description, date.today().strftime(DATE_FMT))
            )
            conn.commit()
        self.page.snack_bar = ft.SnackBar(ft.Text(f"Badge Earned: {name}!"), bgcolor=ft.Colors.AMBER_700)
        self.page.snack_bar.open = True
        self.page.update()

    def check_badges(self):
        cur_s, best_s, cur_w, best_w = streaks(self.db_path)
        if cur_s >= 7:
            self.award_badge("7-Day Sleep Streak", "Slept on time for 7 consecutive days")
        if cur_w >= 7:
            self.award_badge("7-Day Wake Streak", "Woke on time for 7 consecutive days")

    def refresh_table(self):
        rows = fetch_logs(self.db_path)
        self.table.rows.clear()
        for r in rows[::-1]:
            d, st, wt, dur, os, ow, qual, dream = r
            dream_display = dream[:20] + "..." if dream and len(dream) > 20 else dream or "-"
            self.table.rows.append(
                ft.DataRow(
                    cells=[
                        ft.DataCell(ft.Text(d)),
                        ft.DataCell(ft.Text(st)),
                        ft.DataCell(ft.Text(wt)),
                        ft.DataCell(ft.Text(minutes_to_hhmm(dur))),
                        ft.DataCell(
                            ft.Icon(ft.Icons.CHECK_CIRCLE, color=ft.Colors.LIGHT_GREEN_ACCENT) if os else ft.Icon(
                                ft.Icons.CANCEL, color=ft.Colors.RED_ACCENT)),
                        ft.DataCell(ft.Icon(ft.Icons.CHECK_CIRCLE, color=ft.Colors.CYAN_ACCENT) if ow else ft.Icon(
                            ft.Icons.CANCEL, color=ft.Colors.DEEP_ORANGE_ACCENT)),
                        ft.DataCell(ft.Text(str(qual))),
                        ft.DataCell(
                            ft.TextButton(
                                dream_display,
                                on_click=lambda e, text=dream: self.show_dream_dialog(text),
                                tooltip=dream or "No dream recorded"
                            )
                        ),
                        ft.DataCell(
                            ft.Row(
                                spacing=8,
                                controls=[
                                    ft.IconButton(icon=ft.Icons.EDIT, tooltip="Edit", icon_size=20,
                                                  on_click=lambda e, day=d, _st=st, _wt=wt,
                                                                  _qual=qual, _dream=dream: self.load_into_form(day, _st, _wt,
                                                                                                  _qual, _dream)),
                                    ft.IconButton(icon=ft.Icons.DELETE_OUTLINE, tooltip="Delete", icon_size=20,
                                                  on_click=lambda e, day=d: self.delete_and_refresh(day)),
                                ],
                            )
                        ),
                    ]
                )
            )
        if self.table.page:
            self.table.update()

    def delete_and_refresh(self, day):
        delete_log(self.db_path, day)
        self.refresh_all()

    def refresh_charts(self):
        entries = fetch_logs(self.db_path)
        self.duration_card.content = self.build_duration_line(entries)
        self.bedtime_card.content = self.build_bedtime_bar(entries, get_settings(self.db_path)["target_sleep"])
        self.pie_card.content = self.build_pie_on_time(entries)
        if self.duration_card.page:
            self.duration_card.update()
        if self.bedtime_card.page:
            self.bedtime_card.update()
        if self.pie_card.page:
            self.pie_card.update()

    def refresh_stats(self):
        cur_s, best_s, cur_w, best_w = streaks(self.db_path)
        self.sleep_streak_value.value = str(cur_s)
        self.sleep_best_value.value = str(best_s)
        self.wake_streak_value.value = str(cur_w)
        self.wake_best_value.value = str(best_w)
        rows = fetch_logs(self.db_path)
        if rows:
            avg = sum(r[3] for r in rows[-14:]) // len(rows[-14:])
            self.avg_duration_value.value = f"{avg // 60}h {avg % 60}m"
            debt = sum(max(0, self.settings["min_sleep"] - r[3]) for r in rows[-30:])
            self.sleep_debt_value.value = minutes_to_hhmm(debt)
        else:
            self.avg_duration_value.value = "0h 0m"
            self.sleep_debt_value.value = "0h 0m"
        self.check_badges()
        if self.sleep_streak_value.page:
            self.sleep_streak_value.update()
        if self.sleep_best_value.page:
            self.sleep_best_value.update()
        if self.wake_streak_value.page:
            self.wake_streak_value.update()
        if self.wake_best_value.page:
            self.wake_best_value.update()
        if self.avg_duration_value.page:
            self.avg_duration_value.update()
        if self.sleep_debt_value.page:
            self.sleep_debt_value.update()

    def refresh_all(self):
        self.refresh_table()
        self.refresh_charts()
        self.refresh_stats()

    def load_into_form(self, day: str, st: str, wt: str, qual: int, dream: Optional[str] = None):
        self.day_field.value = day
        self.sleep_field.value = st
        self.wake_field.value = wt
        self.quality_dropdown.value = str(qual)
        self.dream_field.value = dream or ""
        self.page.update()

    def build_dashboard(self):
        with sqlite3.connect(self.db_path) as conn:
            c = conn.cursor()
            c.execute("SELECT name, description, earned_date FROM achievements ORDER BY earned_date DESC")
            badges = [
                ft.Container(
                    ft.ListTile(title=ft.Text(name, size=16, text_align=ft.TextAlign.CENTER),
                                subtitle=ft.Text(f"{description}\nEarned: {earned_date}",
                                                 text_align=ft.TextAlign.CENTER, size=12)),
                    gradient=ft.LinearGradient(colors=[ft.Colors.CYAN_700, ft.Colors.BLUE_700]),
                    width=180,
                    height=260,
                    border_radius=12,
                    col={"xs": 12, "sm": 6, "md": 3}
                )
                for name, description, earned_date in c.fetchall()
            ]
        return ft.Container(
            padding=15,
            gradient=sleep_g,
            content=ft.Column(
                controls=[
                    ft.ResponsiveRow(
                        controls=[
                            self.stat_card("Current sleep streak", self.sleep_streak_value, ft.Icons.FLARE,
                                           "Consecutive days slept on time"),
                            self.stat_card("Best sleep streak", self.sleep_best_value, ft.Icons.STAR_BORDER,
                                           "Longest on-time sleep streak"),
                            self.stat_card("Current wake streak", self.wake_streak_value, ft.Icons.WB_SUNNY_OUTLINED,
                                           "Consecutive days woke on time"),
                            self.stat_card("Best wake streak", self.wake_best_value, ft.Icons.STAR_BORDER,
                                           "Longest on-time wake streak"),
                            self.stat_card("Avg sleep (14d)", self.avg_duration_value, ft.Icons.SHOW_CHART,
                                           "Average duration over last 14 days"),
                            self.stat_card("30d Sleep Debt", self.sleep_debt_value, ft.Icons.WARNING,
                                           "Cumulative sleep shortfall over last 30 days"),
                        ],
                    ),
                    ft.ResponsiveRow(
                        controls=[
                            ft.Container(expand=1, content=self.duration_card),
                            ft.Container(expand=1, content=self.bedtime_card),
                            ft.Container(expand=1, content=self.pie_card),
                        ],
                    ),
                    ft.Text("Achievements", size=16, weight=ft.FontWeight.W_600),
                    ft.ResponsiveRow(controls=badges, spacing=8),
                ],
                scroll=ft.ScrollMode.AUTO
            )
        )

    def build_log_form(self):
        return ft.Container(
            padding=15,
            gradient=sleep_g,
            content=ft.Column(
                spacing=12,
                controls=[
                    ft.Text("Log your sleep", size=16, weight=ft.FontWeight.BOLD),
                    ft.Row(
                        spacing=10,
                        controls=[
                            self.day_field, self.day_btn,
                            self.sleep_field, self.sleep_btn,
                            self.wake_field, self.wake_btn,
                        ],
                        wrap=True,
                    ),
                    ft.Row(
                        spacing=10,
                        controls=[self.quality_dropdown, self.dream_field],
                        wrap=True,
                    ),
                    ft.Row(spacing=10, controls=[self.save_btn, self.clear_btn]),
                    ft.Divider(height=1, color=ft.Colors.WHITE10),
                    ft.Text("History", size=16, weight=ft.FontWeight.W_600),
                    ft.Row([ft.Container(content=self.table, bgcolor=ft.Colors.WHITE10, border_radius=12, padding=8)],
                           scroll=ft.ScrollMode.AUTO)
                ],
                scroll=ft.ScrollMode.AUTO
            )
        )

    def build_analytics_view(self):
        return ft.Container(
            padding=15,
            gradient=ft.LinearGradient(colors=[ft.Colors.PURPLE, ft.Colors.BLUE_800, ft.Colors.INDIGO_800]),
            content=ft.Column(
                spacing=12,
                controls=[
                    ft.Text("Analytics", size=16, weight=ft.FontWeight.BOLD),
                    ft.ResponsiveRow(
                        controls=[
                            ft.Container(expand=1, content=self.duration_card, col={"xs": 12, "sm": 6, "md": 4}),
                            ft.Container(expand=1, content=self.bedtime_card, col={"xs": 12, "sm": 6, "md": 4}),
                            ft.Container(expand=1, content=self.pie_card, col={"xs": 12, "sm": 6, "md": 4}),
                        ]
                    ),
                ],
                scroll=ft.ScrollMode.AUTO
            )
        )

    def build_settings_view(self):
        return ft.Container(
            padding=15,
            gradient=sleep_g,
            content=ft.Column(
                spacing=12,
                controls=[
                    ft.Text("Targets & Rules", size=16, weight=ft.FontWeight.BOLD),
                    ft.Row(spacing=10, controls=[self.target_sleep_field, self.target_wake_field], wrap=True),
                    ft.Row(spacing=10, controls=[self.tolerance_field, self.min_sleep_field], wrap=True),
                    self.theme_switch,
                    self.settings_save_btn,
                    ft.Text(
                        "On-time rules: \n• Sleep on or before target + tolerance.\n• Wake on or after target − tolerance.\n• Duration is auto-computed across midnight.",
                        color=ft.Colors.BLUE_GREY_100, size=12,
                    ),
                    # Note: File export/import disabled for Android compatibility.
                    # Future implementation could use page.client_storage or Android native file picker.
                ],
                scroll=ft.ScrollMode.AUTO
            )
        )

    def get_content(self):
        return self.content

def main(page: ft.Page):
    page.title = "Lewis Sleep Application"
    app = SleepTrackerApp(page, db_path="sleep_tracker.db")
    content = app.get_content()
    app.initialize_ui()
    page.add(ft.Container(content=content, expand=True))

if __name__ == "__main__":
    ft.app(target=main, assets_dir="assets")