-- PostgreSQL 14+. Запуск в новой базе club_manager.
BEGIN;
CREATE DOMAIN nonempty_text AS varchar(100) CHECK (length(btrim(VALUE)) > 0);
CREATE DOMAIN positive_money AS numeric(12,2) CHECK (VALUE > 0);
CREATE DOMAIN club_phone AS varchar(24) CHECK (VALUE ~ '^[+0-9() -]{7,24}$' AND VALUE ~ '[0-9]');
CREATE TABLE clients (
 id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 last_name nonempty_text NOT NULL, first_name nonempty_text NOT NULL,
 phone club_phone NOT NULL
);
CREATE TABLE staff (
 id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 last_name nonempty_text NOT NULL, first_name nonempty_text NOT NULL,
 role varchar(20) NOT NULL CHECK (role IN ('Администратор','Управляющий')),
 login nonempty_text NOT NULL UNIQUE,
 password_hash text NOT NULL CHECK (length(password_hash)>0),
 active boolean NOT NULL DEFAULT true
);
CREATE TABLE halls (
 id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 name nonempty_text NOT NULL UNIQUE, hourly_rate positive_money NOT NULL
);
CREATE TABLE computers (
 id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 number integer NOT NULL UNIQUE CHECK (number>0),
 hall_id integer NOT NULL REFERENCES halls(id) ON DELETE RESTRICT,
 status varchar(24) NOT NULL CHECK (status IN ('Исправен','На обслуживании'))
);
CREATE TABLE bookings (
 id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 client_id integer NOT NULL REFERENCES clients(id) ON DELETE RESTRICT,
 computer_id integer NOT NULL REFERENCES computers(id) ON DELETE RESTRICT,
 staff_id integer NOT NULL REFERENCES staff(id) ON DELETE RESTRICT,
 created_at timestamp NOT NULL DEFAULT date_trunc('minute',localtimestamp),
 starts_at timestamp NOT NULL, ends_at timestamp NOT NULL,
 hourly_rate positive_money NOT NULL,
 status varchar(20) NOT NULL DEFAULT 'Оформлена' CHECK (status IN ('Оформлена','Идёт игра','Завершена','Отменена')),
 CONSTRAINT booking_times CHECK (ends_at>starts_at AND starts_at>=created_at AND extract(second FROM starts_at)=0 AND extract(second FROM ends_at)=0)
);
CREATE TABLE sessions (
 id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 booking_id integer NOT NULL UNIQUE REFERENCES bookings(id) ON DELETE RESTRICT,
 starts_at timestamp NOT NULL, ends_at timestamp,
 CONSTRAINT session_times CHECK (extract(second FROM starts_at)=0 AND (ends_at IS NULL OR (ends_at>starts_at AND extract(second FROM ends_at)=0)))
);
CREATE TABLE payments (
 id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 session_id integer NOT NULL UNIQUE REFERENCES sessions(id) ON DELETE RESTRICT,
 paid_at timestamp NOT NULL DEFAULT date_trunc('minute',localtimestamp) CHECK (extract(second FROM paid_at)=0),
 method varchar(12) NOT NULL CHECK (method IN ('Наличные','Карта')),
 amount positive_money NOT NULL
);
CREATE INDEX clients_phone_idx ON clients(phone);
CREATE INDEX bookings_computer_idx ON bookings(computer_id,starts_at,ends_at);
CREATE INDEX bookings_client_idx ON bookings(client_id,starts_at,ends_at);
CREATE INDEX payments_date_idx ON payments(paid_at);
-- Общая транзакционная блокировка сериализует изменения расписания.
-- Это небольшая локальная БД: приоритет — непротиворечивость данных.
CREATE FUNCTION club_lock() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 PERFORM pg_advisory_xact_lock(617271);
 RETURN NULL;
END $$;
CREATE TRIGGER lock_bookings BEFORE INSERT OR UPDATE OR DELETE ON bookings FOR EACH STATEMENT EXECUTE FUNCTION club_lock();
CREATE TRIGGER lock_sessions BEFORE INSERT OR UPDATE OR DELETE ON sessions FOR EACH STATEMENT EXECUTE FUNCTION club_lock();
CREATE TRIGGER lock_payments BEFORE INSERT OR UPDATE OR DELETE ON payments FOR EACH STATEMENT EXECUTE FUNCTION club_lock();
CREATE TRIGGER lock_computers BEFORE INSERT OR UPDATE OR DELETE ON computers FOR EACH STATEMENT EXECUTE FUNCTION club_lock();
CREATE FUNCTION booking_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE s sessions%ROWTYPE;
BEGIN
 IF TG_OP='INSERT' AND NEW.status IN ('Оформлена','Идёт игра') AND NEW.starts_at < date_trunc('minute',localtimestamp) THEN
  RAISE EXCEPTION 'Нельзя оформить бронь на прошедшее время';
 END IF;
 IF TG_OP='UPDATE' AND NEW.starts_at IS DISTINCT FROM OLD.starts_at AND NEW.starts_at < date_trunc('minute',localtimestamp) THEN
  RAISE EXCEPTION 'Нельзя перенести бронь на прошедшее время';
 END IF;
 IF TG_OP='UPDATE' AND NEW.hourly_rate<>OLD.hourly_rate THEN RAISE EXCEPTION 'Цена часа зафиксирована при оформлении брони'; END IF;
 IF TG_OP='INSERT' OR (TG_OP='UPDATE' AND NEW.staff_id<>OLD.staff_id) THEN
  IF NOT EXISTS (SELECT 1 FROM staff WHERE id=NEW.staff_id AND active) THEN RAISE EXCEPTION 'Сотрудник неактивен или отсутствует'; END IF;
 END IF;
 IF NEW.status IN ('Оформлена','Идёт игра') THEN
  IF NOT EXISTS (SELECT 1 FROM computers WHERE id=NEW.computer_id AND status='Исправен') THEN
   RAISE EXCEPTION 'Компьютер отсутствует или находится на обслуживании';
  END IF;
  IF EXISTS (SELECT 1 FROM bookings b WHERE b.id<>NEW.id AND b.status IN ('Оформлена','Идёт игра') AND b.computer_id=NEW.computer_id AND b.starts_at<NEW.ends_at AND b.ends_at>NEW.starts_at) THEN
   RAISE EXCEPTION 'Компьютер уже забронирован на это время';
  END IF;
  IF EXISTS (SELECT 1 FROM bookings b WHERE b.id<>NEW.id AND b.status IN ('Оформлена','Идёт игра') AND b.client_id=NEW.client_id AND b.starts_at<NEW.ends_at AND b.ends_at>NEW.starts_at) THEN
   RAISE EXCEPTION 'У клиента уже есть бронь на это время';
  END IF;
 END IF;
 IF TG_OP='INSERT' AND NEW.status='Оформлена' THEN
  SELECT h.hourly_rate INTO NEW.hourly_rate FROM halls h JOIN computers c ON c.hall_id=h.id WHERE c.id=NEW.computer_id;
 END IF;
 SELECT * INTO s FROM sessions WHERE booking_id=NEW.id;
 IF FOUND THEN
  IF NEW.starts_at>s.starts_at OR NEW.ends_at<coalesce(s.ends_at,s.starts_at) THEN
   RAISE EXCEPTION 'Время сеанса должно находиться внутри брони';
  END IF;
  IF NEW.status <> (CASE WHEN s.ends_at IS NULL THEN 'Идёт игра' ELSE 'Завершена' END) THEN
   RAISE EXCEPTION 'Статус брони определяется связанным сеансом';
  END IF;
  IF TG_OP='UPDATE' AND (NEW.hourly_rate<>OLD.hourly_rate OR NEW.computer_id<>OLD.computer_id OR NEW.client_id<>OLD.client_id) THEN
   RAISE EXCEPTION 'Нельзя изменить клиента, компьютер или цену после начала сеанса';
  END IF;
 ELSIF TG_OP='UPDATE' AND NEW.status IN ('Идёт игра','Завершена') THEN
  RAISE EXCEPTION 'Сначала добавьте игровой сеанс';
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER booking_rules BEFORE INSERT OR UPDATE ON bookings FOR EACH ROW EXECUTE FUNCTION booking_guard();
CREATE FUNCTION computer_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF NEW.status='На обслуживании' AND EXISTS (SELECT 1 FROM bookings WHERE computer_id=NEW.id AND status IN ('Оформлена','Идёт игра') AND ends_at>localtimestamp) THEN
  RAISE EXCEPTION 'Сначала отмените действующие брони или завершите сеанс';
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER computer_rules BEFORE UPDATE ON computers FOR EACH ROW EXECUTE FUNCTION computer_guard();
CREATE FUNCTION session_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE b bookings%ROWTYPE;
BEGIN
 SELECT * INTO b FROM bookings WHERE id=NEW.booking_id;
 IF NOT FOUND THEN RAISE EXCEPTION 'Бронь не найдена'; END IF;
 IF b.status='Отменена' THEN RAISE EXCEPTION 'Нельзя начать сеанс по отменённой брони'; END IF;
 IF NEW.starts_at<b.starts_at OR NEW.starts_at>=b.ends_at OR coalesce(NEW.ends_at,NEW.starts_at)>b.ends_at THEN
  RAISE EXCEPTION 'Игровой сеанс должен быть внутри интервала брони';
 END IF;
 IF NEW.starts_at>date_trunc('minute',localtimestamp) OR NEW.ends_at>date_trunc('minute',localtimestamp) THEN
  RAISE EXCEPTION 'Фактическое время игры не может быть в будущем';
 END IF;
 IF NEW.ends_at IS NULL AND (b.ends_at<=localtimestamp OR NOT EXISTS (SELECT 1 FROM computers WHERE id=b.computer_id AND status='Исправен')) THEN
  RAISE EXCEPTION 'Время брони истекло или ПК недоступен';
 END IF;
 IF TG_OP='UPDATE' AND NEW.booking_id<>OLD.booking_id THEN RAISE EXCEPTION 'Номер брони сеанса менять нельзя'; END IF;
 IF TG_OP='UPDATE' AND EXISTS (SELECT 1 FROM payments WHERE session_id=OLD.id) AND (NEW.starts_at<>OLD.starts_at OR NEW.ends_at IS DISTINCT FROM OLD.ends_at) THEN
  RAISE EXCEPTION 'Нельзя изменить оплаченный сеанс';
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER session_rules BEFORE INSERT OR UPDATE ON sessions FOR EACH ROW EXECUTE FUNCTION session_guard();
CREATE FUNCTION session_sync() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP='DELETE' THEN
  UPDATE bookings SET status=CASE WHEN ends_at<=localtimestamp THEN 'Отменена' ELSE 'Оформлена' END WHERE id=OLD.booking_id;
  RETURN OLD;
 END IF;
 UPDATE bookings SET status=CASE WHEN NEW.ends_at IS NULL THEN 'Идёт игра' ELSE 'Завершена' END WHERE id=NEW.booking_id;
 RETURN NEW;
END $$;
CREATE TRIGGER session_status AFTER INSERT OR UPDATE OR DELETE ON sessions FOR EACH ROW EXECUTE FUNCTION session_sync();
CREATE FUNCTION session_cost(p_session integer) RETURNS numeric LANGUAGE sql STABLE AS $$
 SELECT round(b.hourly_rate * extract(epoch FROM (s.ends_at-s.starts_at))/3600,2)
 FROM sessions s JOIN bookings b ON b.id=s.booking_id WHERE s.id=p_session
$$;
CREATE FUNCTION payment_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE finish timestamp; due numeric;
BEGIN
 SELECT ends_at INTO finish FROM sessions WHERE id=NEW.session_id;
 IF finish IS NULL THEN RAISE EXCEPTION 'Оплата возможна только после завершения сеанса'; END IF;
 IF NEW.paid_at<finish OR NEW.paid_at>date_trunc('minute',localtimestamp) THEN RAISE EXCEPTION 'Некорректное время оплаты'; END IF;
 due:=session_cost(NEW.session_id);
 IF NEW.amount IS DISTINCT FROM due THEN RAISE EXCEPTION 'Оплата должна равняться стоимости сеанса: % руб.',due; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER payment_rules BEFORE INSERT OR UPDATE ON payments FOR EACH ROW EXECUTE FUNCTION payment_guard();
CREATE FUNCTION finish_expired() RETURNS void LANGUAGE plpgsql AS $$
BEGIN
 PERFORM pg_advisory_xact_lock(617271);
 UPDATE sessions s SET ends_at=b.ends_at FROM bookings b WHERE b.id=s.booking_id AND s.ends_at IS NULL AND b.ends_at<=localtimestamp;
 UPDATE bookings b SET status='Отменена' WHERE status='Оформлена' AND ends_at<=localtimestamp AND NOT EXISTS (SELECT 1 FROM sessions WHERE booking_id=b.id);
END $$;
COMMIT;
