BEGIN;
INSERT INTO clients(last_name,first_name,phone) VALUES
 ('Соколов','Иван','+7 (900) 000-00-00'),('Петрова','Мария','+7 (900) 000-00-01'),('Ким','Александр','+7 (900) 000-00-02'),('Орлов','Дмитрий','+7 (900) 000-00-03');
INSERT INTO staff(last_name,first_name,role,login,password_hash,active) VALUES
 ('Орлова','Анна','Администратор','admin','scrypt:32768:8:1$Ep4OIDf3WQjT10Ii$532db410375f3aa1eb5c77eba0d9977a74b0642447913e6f96cbc2326aaaef0fad1fcdb32bf5812ef559e77b5972ea1e4d329c819224023bd1c4ac1b3e4afbaa',true),
 ('Волков','Сергей','Управляющий','manager','scrypt:32768:8:1$kppW6xlAlv8R3gFi$b11a5cfcc824e6ef1edfb884fd38b05d7afd91631db10a5b2977fe9dc22e305a0040e9169b7cf8f7d0bec6b0d3e8c80910fb553e066ca41e31942e1b0ebea459',true),
 ('Попов','Илья','Администратор','staff','scrypt:32768:8:1$7Zlb6q62RzZX5O5b$03c978e03c03d25a08cbe38b159be259d02b50f023c2b66304598eed20b7ba62b98330bf3c70a197649ac0da5b3dfdf787a78f8c36809a4c2122aa5145c44049',false);
INSERT INTO halls(name,hourly_rate) VALUES ('Стандарт',180),('VIP',300);
INSERT INTO computers(number,hall_id,status) VALUES (12,1,'Исправен'),(13,1,'Исправен'),(14,1,'На обслуживании'),(21,2,'Исправен'),(22,2,'Исправен');
-- Исторические документы: завершённые брони с фактическими сеансами.
INSERT INTO bookings(client_id,computer_id,staff_id,created_at,starts_at,ends_at,hourly_rate,status) VALUES
 (1,1,1,'2026-12-10 12:00','2026-12-12 18:00','2026-12-12 20:00',180,'Завершена'),
 (2,4,1,'2026-12-12 10:00','2026-12-12 16:00','2026-12-12 18:00',300,'Завершена'),
 (3,2,1,'2026-12-12 10:00','2026-12-12 15:00','2026-12-12 16:30',180,'Завершена'),
 (4,5,1,'2026-12-12 10:00','2026-12-12 19:00','2026-12-12 20:00',300,'Отменена');
INSERT INTO sessions(booking_id,starts_at,ends_at) VALUES
 (1,'2026-12-12 18:10','2026-12-12 19:40'),
 (2,'2026-12-12 16:00','2026-12-12 17:00'),
 (3,'2026-12-12 15:10','2026-12-12 16:10');
INSERT INTO payments(session_id,paid_at,method,amount) VALUES
 (1,'2026-12-12 19:42','Карта',270),
 (2,'2026-12-12 17:05','Наличные',300);
-- Будущие брони относительно даты запуска.
INSERT INTO bookings(client_id,computer_id,staff_id,starts_at,ends_at,hourly_rate) VALUES
 (1,1,1,current_date+interval '1 day 18 hours',current_date+interval '1 day 20 hours',180),
 (2,4,1,current_date+interval '1 day 17 hours',current_date+interval '1 day 19 hours',300),
 (3,2,2,current_date+interval '2 days 16 hours',current_date+interval '2 days 18 hours',180);
COMMIT;
