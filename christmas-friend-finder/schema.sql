-- Christmas Friend Finder Database Schema (MySQL / MariaDB)

CREATE DATABASE IF NOT EXISTS christmas_friend_finder
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE christmas_friend_finder;

CREATE TABLE IF NOT EXISTS Participants (
    participant_id INT AUTO_INCREMENT PRIMARY KEY,
    participant_name VARCHAR(100) NOT NULL,
    has_drawn BOOLEAN NOT NULL DEFAULT FALSE,
    is_available BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_participant_name (participant_name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS Friend_Assignments (
    assignment_id INT AUTO_INCREMENT PRIMARY KEY,
    giver_id INT NOT NULL,
    receiver_id INT NOT NULL,
    assigned_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_giver (giver_id),
    UNIQUE KEY uq_receiver (receiver_id),
    CONSTRAINT fk_assignments_giver
        FOREIGN KEY (giver_id) REFERENCES Participants(participant_id)
        ON DELETE CASCADE,
    CONSTRAINT fk_assignments_receiver
        FOREIGN KEY (receiver_id) REFERENCES Participants(participant_id)
        ON DELETE CASCADE,
    CONSTRAINT chk_no_self_assignment CHECK (giver_id <> receiver_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE OR REPLACE VIEW Available_Participants AS
SELECT participant_id, participant_name
FROM Participants
WHERE is_available = TRUE;
