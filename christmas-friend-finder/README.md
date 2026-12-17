# Christmas Friend Finder 🎄

A festive, database-backed Secret Santa / Christmas Friend Finder web application featuring an animated spinning wheel, snowfall & holiday string lights, atomic MySQL transactions, and strict one-draw-per-participant enforcement.

## Features

- **Festive Login Page (`/`):** Validates registered participants against the MySQL database, blocks unregistered names, and prevents anyone who has already drawn from participating again.
- **Interactive Spinning Wheel (`/wheel`):**
  - Displays all currently available participants in distinct festive slices.
  - Temporarily excludes only the logged-in participant's own name from their wheel without ever deleting them from the database.
  - Uses smooth easing animation, a top pointer with tick feedback, optional Web Audio chimes, and a live server-synchronized assignment.
- **Atomic MySQL Assignment Logic:**
  - Uses InnoDB transactions and row-level `SELECT ... FOR UPDATE` locks to prevent two participants from selecting the same person simultaneously.
  - Prevents self-assignments and final-participant deadlocks.
  - Permanently removes the selected receiver from the available selection pool (`is_available = FALSE`) while keeping all participant records intact so everyone can still log in as a giver.
- **Private Result Reveal (`/result`):**
  - Displays `"🎄 Your Christmas Friend is... <NAME>! 🎁"` and `"Make their Christmas special!"` with confetti and an animated gift box.
  - Only the logged-in participant who made the draw can view their result; refreshing or navigating back to `/wheel` will never allow a redraw.
- **Organizer Panel (`/organizer`):**
  - Passcode-protected (`santa2026` by default, configurable via `ORGANIZER_PIN`) guest list management and event reset without ever exposing who drew whom.

## Database Schema

Defined in `schema.sql` (auto-initialized on startup in database `christmas_friend_finder`):

- **`Participants`**: `participant_id`, `participant_name` (unique), `has_drawn`, `is_available`, `created_at`
- **`Friend_Assignments`**: `assignment_id`, `giver_id` (unique), `receiver_id` (unique), `assigned_at`, with `CHECK (giver_id <> receiver_id)`
- **`Available_Participants` (view)**: `SELECT participant_id, participant_name FROM Participants WHERE is_available = TRUE`

Default seeded participants: `Ashtami`, `Anju`, `Rahul`, `Arjun`, `Meera`.

## Running the Website

1. Double-click `start.bat` (or run from PowerShell):
   ```powershell
   .\start.bat
   ```
   This starts the local MySQL/MariaDB server if it isn't already running and launches the Flask server at `http://127.0.0.1:5000`.
2. Open `http://127.0.0.1:5000` in your browser.

### Environment Variables (Optional)

- `MYSQL_HOST` (default `127.0.0.1`)
- `MYSQL_PORT` (default `3306`)
- `MYSQL_USER` (default `root`)
- `MYSQL_PASSWORD` (default empty)
- `MYSQL_DATABASE` (default `christmas_friend_finder`)
- `ORGANIZER_PIN` (default `santa2026`)
- `FLASK_SECRET_KEY` (auto-generated and persisted to `.secret_key` if unset)

## Running Tests

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```
