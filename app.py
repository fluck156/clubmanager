"""Локальное учебное приложение: Flask + PostgreSQL."""
import os, secrets, threading, time
from datetime import datetime, date
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, session, flash, abort
from psycopg import connect, Error, sql
from psycopg.rows import dict_row
from werkzeug.security import generate_password_hash, check_password_hash

app=Flask(__name__)
app.secret_key=os.environ.get('SECRET_KEY') or secrets.token_hex(32)
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Lax')
DSN=os.environ.get('DATABASE_URL','postgresql://postgres:postgres@localhost:5432/club_manager')
def db(): return connect(DSN,row_factory=dict_row)
# field: name, label, type, optional options/query
def f(name,label,kind='text',extra=None): return dict(name=name,label=label,kind=kind,extra=extra)
def m(title,singular,fields,query,cols,manager=False): return dict(title=title,singular=singular,fields=fields,query=query,cols=cols,manager=manager)
TABLES={
 'clients':m('Клиенты','Клиент',[f('last_name','Фамилия'),f('first_name','Имя'),f('phone','Телефон','tel')],
  'SELECT * FROM clients',[('id','Код'),('last_name','Фамилия'),('first_name','Имя'),('phone','Телефон')]),
 'staff':m('Сотрудники','Сотрудник',[f('last_name','Фамилия'),f('first_name','Имя'),f('role','Роль','select',['Администратор','Управляющий']),f('login','Логин'),f('password','Пароль','password'),f('active','Активен','bool')],
  'SELECT id,last_name,first_name,role,login,active FROM staff',[('id','Код'),('last_name','Фамилия'),('first_name','Имя'),('role','Роль'),('login','Логин'),('active','Активен')],True),
 'halls':m('Залы','Зал',[f('name','Название'),f('hourly_rate','Цена часа, ₽','money')],
  'SELECT * FROM halls',[('id','Код'),('name','Название'),('hourly_rate','Цена часа, ₽')],True),
 'computers':m('Компьютеры','Компьютер',[f('number','Номер ПК','positive'),f('hall_id','Зал','fk','SELECT id,name AS label FROM halls ORDER BY name'),f('status','Состояние','select',['Исправен','На обслуживании'])],
  'SELECT c.*,h.name AS hall FROM computers c JOIN halls h ON h.id=c.hall_id',[('id','Код'),('number','Номер ПК'),('hall','Зал'),('status','Состояние')],True),
 'bookings':m('Бронирования','Бронирование',[f('client_id','Клиент','fk',"SELECT id,last_name||' '||first_name||' — '||phone AS label FROM clients ORDER BY last_name"),f('computer_id','Компьютер','fk',"SELECT c.id,'ПК № '||c.number||' — '||h.name||' ('||c.status||')' AS label FROM computers c JOIN halls h ON h.id=c.hall_id ORDER BY c.number"),f('staff_id','Сотрудник','fk',"SELECT id,last_name||' '||first_name||CASE WHEN active THEN '' ELSE ' (неактивен)' END AS label FROM staff ORDER BY last_name"),f('starts_at','Начало брони','datetime-local'),f('ends_at','Конец брони','datetime-local'),f('hourly_rate','Цена часа, ₽','money'),f('status','Статус','select',['Оформлена','Идёт игра','Завершена','Отменена'])],
  """SELECT b.*,c.last_name||' '||c.first_name AS client,'ПК № '||p.number||' / '||h.name AS computer,
  s.last_name||' '||s.first_name AS staff FROM bookings b JOIN clients c ON c.id=b.client_id JOIN computers p ON p.id=b.computer_id JOIN halls h ON h.id=p.hall_id JOIN staff s ON s.id=b.staff_id""",
  [('id','№'),('client','Клиент'),('computer','Место'),('staff','Сотрудник'),('starts_at','Начало'),('ends_at','Конец'),('hourly_rate','₽/ч'),('status','Статус')]),
 'sessions':m('Игровые сеансы','Сеанс',[f('booking_id','Бронирование','fk',"SELECT b.id,'Бронь № '||b.id||' — '||c.last_name||' '||c.first_name||', ПК № '||p.number||' / '||to_char(b.starts_at,'DD.MM HH24:MI') AS label FROM bookings b JOIN clients c ON c.id=b.client_id JOIN computers p ON p.id=b.computer_id ORDER BY b.id DESC"),f('starts_at','Начало игры','datetime-local'),f('ends_at','Конец игры (пусто, если идёт)','optional_datetime')],
  """SELECT s.*, 'Бронь № '||b.id||' / '||c.last_name||' '||c.first_name AS booking,
  round(extract(epoch FROM (s.ends_at-s.starts_at))/60) AS minutes,session_cost(s.id) AS cost
  FROM sessions s JOIN bookings b ON b.id=s.booking_id JOIN clients c ON c.id=b.client_id""",
  [('id','№'),('booking','Бронирование'),('starts_at','Начало'),('ends_at','Конец'),('minutes','Минут'),('cost','К оплате, ₽')]),
 'payments':m('Платежи','Платёж',[f('session_id','Сеанс','fk',"SELECT s.id,'Сеанс № '||s.id||' — '||c.last_name||' '||c.first_name||' / '||coalesce(session_cost(s.id)::text,'не завершён')||' ₽' AS label FROM sessions s JOIN bookings b ON b.id=s.booking_id JOIN clients c ON c.id=b.client_id ORDER BY s.id DESC"),f('paid_at','Дата и время','datetime-local'),f('method','Способ','select',['Карта','Наличные']),f('amount','Сумма, ₽','money')],
  """SELECT p.*,'Сеанс № '||s.id||' / '||c.last_name||' '||c.first_name AS session FROM payments p JOIN sessions s ON s.id=p.session_id JOIN bookings b ON b.id=s.booking_id JOIN clients c ON c.id=b.client_id""",
  [('id','№'),('session','Сеанс'),('paid_at','Дата оплаты'),('method','Способ'),('amount','Сумма, ₽')])
}
@app.template_filter('display')
def display(v):
 if v is None:return '—'
 if isinstance(v,bool):return 'Да' if v else 'Нет'
 if isinstance(v,datetime):return v.strftime('%d.%m.%Y %H:%M')
 return str(v)
@app.template_filter('input_value')
def input_value(v):
 if isinstance(v,datetime):return v.strftime('%Y-%m-%dT%H:%M')
 if v is None:return ''
 return str(v)
def csrf():
 if 'csrf' not in session:session['csrf']=secrets.token_urlsafe(24)
 return session['csrf']
@app.context_processor
def common():return dict(tables=TABLES,csrf=csrf,user=getattr(request,'club_user',None))
@app.before_request
def before():
 if request.method=='POST' and not secrets.compare_digest(request.form.get('csrf',''),csrf()):abort(400)
 request.club_user=None
 if session.get('staff_id'):
  with db() as c:
   request.club_user=c.execute('SELECT id,last_name,first_name,role FROM staff WHERE id=%s AND active',(session['staff_id'],)).fetchone()
  if not request.club_user:session.clear()
def login_required(fn):
 @wraps(fn)
 def inner(*args,**kwargs):
  if not request.club_user:return redirect(url_for('login'))
  return fn(*args,**kwargs)
 return inner
def get_meta(table):
 if table not in TABLES:abort(404)
 meta=TABLES[table]
 return meta
def write_allowed(meta):
 if meta['manager'] and request.club_user['role']!='Управляющий':abort(403)
def msg(e):
 if isinstance(e,Error):
  if e.sqlstate=='23503':return 'Запись связана с другими данными или указан несуществующий объект.'
  if e.sqlstate=='23505':return 'Такое уникальное значение уже существует.'
  if e.sqlstate=='23514':return 'Нарушено ограничение базы: '+str(e.diag.constraint_name or 'проверьте значения')
  if e.sqlstate=='23502':return 'Заполните обязательные поля.'
  if e.sqlstate and e.sqlstate.startswith('22'):return 'Неверный формат или слишком длинное значение.'
  if e.sqlstate=='P0001':return e.diag.message_primary
  return 'База отклонила операцию. Изменения не сохранены.'
 return str(e)
@app.route('/login',methods=['GET','POST'])
def login():
 if request.method=='POST':
  with db() as c:r=c.execute('SELECT id,password_hash FROM staff WHERE login=%s AND active',(request.form.get('login'),)).fetchone()
  if r and check_password_hash(r['password_hash'],request.form.get('password','')):
   session.clear();session['staff_id']=r['id'];return redirect(url_for('home'))
  flash('Неверный логин или пароль.','error')
 return render_template('login.html')
@app.post('/logout')
def logout():
 session.clear();return redirect(url_for('login'))
@app.route('/')
@login_required
def home():
 with db() as c:
  c.execute('SELECT finish_expired()')
  stats=c.execute("""SELECT (SELECT count(*) FROM clients) clients,
   (SELECT count(*) FROM computers WHERE status='Исправен') computers,
   (SELECT count(*) FROM bookings WHERE status IN ('Оформлена','Идёт игра')) bookings,
   (SELECT coalesce(sum(amount),0) FROM payments WHERE paid_at::date=current_date) revenue""").fetchone()
  rows=c.execute(TABLES['bookings']['query']+" WHERE b.status IN ('Оформлена','Идёт игра') ORDER BY b.starts_at LIMIT 10").fetchall()
  pcs=c.execute("""SELECT p.number,p.status,h.name,EXISTS(SELECT 1 FROM bookings b WHERE b.computer_id=p.id AND b.status IN ('Оформлена','Идёт игра') AND localtimestamp>=b.starts_at AND localtimestamp<b.ends_at) busy FROM computers p JOIN halls h ON h.id=p.hall_id ORDER BY h.name,p.number""").fetchall()
 return render_template('home.html',stats=stats,rows=rows,pcs=pcs)
@app.get('/table/<table>')
@login_required
def listing(table):
 meta=get_meta(table);q=request.args.get('q','').strip().casefold()
 with db() as c:
  c.execute('SELECT finish_expired()')
  rows=c.execute('SELECT * FROM ('+meta['query']+') x ORDER BY id DESC').fetchall()
 if q:rows=[r for r in rows if any(q in str(r.get(k,'')).casefold() for k,_ in meta['cols'])]
 return render_template('list.html',meta=meta,table=table,rows=rows,q=q,can_write=not meta['manager'] or request.club_user['role']=='Управляющий')
@app.route('/table/<table>/new',methods=['GET','POST'])
@app.route('/table/<table>/<int:rid>/edit',methods=['GET','POST'])
@login_required
def edit(table,rid=None):
 meta=get_meta(table);write_allowed(meta)
 with db() as c:
  original=c.execute(sql.SQL('SELECT * FROM {} WHERE id=%s').format(sql.Identifier(table)),(rid,)).fetchone() if rid else {}
  if rid and not original:abort(404)
  values=dict(original)
  options={field['name']:c.execute(field['extra']).fetchall() for field in meta['fields'] if field['kind']=='fk'}
 if not rid:
  values.update({'staff_id':request.club_user['id'],'active':True,'status':'Оформлена' if table=='bookings' else 'Исправен','paid_at':datetime.now().replace(second=0,microsecond=0)})
 if request.method=='POST':
  values.update(request.form.to_dict())
  try:
   data={}
   for field in meta['fields']:
    name,kind=field['name'],field['kind']
    val=request.form.get(name,'').strip()
    if name=='password':
     if val:data['password_hash']=generate_password_hash(val)
     elif not rid:raise ValueError('Укажите пароль сотрудника.')
    elif kind=='bool':data[name]=name in request.form;values[name]=data[name]
    elif kind=='optional_datetime':
     if val and len(val)>16:raise ValueError('Введите время с точностью до минуты.')
     data[name]=val or None
    elif table=='bookings' and name=='hourly_rate':data[name]=original['hourly_rate'] if rid else '1' # БД подставляет тариф зала
    elif table=='bookings' and name=='status' and not rid:data[name]='Оформлена'
    elif table=='bookings' and name=='staff_id' and request.club_user['role']!='Управляющий':data[name]=request.club_user['id'] if not rid else original['staff_id']
    else:
     if not val:raise ValueError('Заполните поле «'+field['label']+'».')
     if kind in ('datetime-local','optional_datetime') and len(val)>16:raise ValueError('Введите время с точностью до минуты.')
     data[name]=val
   if table=='staff' and rid==request.club_user['id'] and (not data['active'] or data['role']!='Управляющий'):raise ValueError('Нельзя отключить или понизить свою текущую учётную запись.')
   with db() as c:
    if rid:
     sets=sql.SQL(', ').join(sql.SQL('{}=%s').format(sql.Identifier(k)) for k in data)
     c.execute(sql.SQL('UPDATE {} SET {} WHERE id=%s').format(sql.Identifier(table),sets),list(data.values())+[rid])
    else:
     c.execute(sql.SQL('INSERT INTO {} ({}) VALUES ({})').format(sql.Identifier(table),sql.SQL(',').join(map(sql.Identifier,data)),sql.SQL(',').join(sql.Placeholder() for _ in data)),list(data.values()))
   flash('Запись сохранена.','success');return redirect(url_for('listing',table=table))
  except (Error,ValueError) as e:
   flash(msg(e),'error')
 return render_template('edit.html',table=table,meta=meta,rid=rid,values=values,options=options)
@app.post('/table/<table>/<int:rid>/delete')
@login_required
def delete(table,rid):
 meta=get_meta(table);write_allowed(meta)
 try:
  if table=='staff' and rid==request.club_user['id']:raise ValueError('Нельзя удалить текущую учётную запись.')
  with db() as c:c.execute(sql.SQL('DELETE FROM {} WHERE id=%s').format(sql.Identifier(table)),(rid,))
  flash('Запись удалена.','success')
 except (Error,ValueError) as e:flash(msg(e),'error')
 return redirect(url_for('listing',table=table))
@app.get('/reports')
@login_required
def reports():
 day=request.args.get('day',date.today().isoformat());hall=request.args.get('hall','')
 try:date.fromisoformat(day);hall_id=int(hall) if hall else None
 except ValueError:abort(400)
 with db() as c:
  halls=c.execute('SELECT id,name FROM halls ORDER BY name').fetchall()
  rows=c.execute("""SELECT p.number,h.name,coalesce(sum(CASE WHEN s.ends_at IS NOT NULL AND s.starts_at<(%s::date+1) AND s.ends_at>%s::date THEN extract(epoch FROM (least(s.ends_at,%s::date+1)-greatest(s.starts_at,%s::date)))/60 ELSE 0 END),0)::numeric(12,1) minutes,
  coalesce(sum(CASE WHEN pay.paid_at::date=%s::date THEN pay.amount ELSE 0 END),0) revenue,
  count(s.id) FILTER(WHERE s.ends_at::date=%s::date AND pay.id IS NULL) unpaid
  FROM computers p JOIN halls h ON h.id=p.hall_id LEFT JOIN bookings b ON b.computer_id=p.id LEFT JOIN sessions s ON s.booking_id=b.id LEFT JOIN payments pay ON pay.session_id=s.id
  WHERE (%s::integer IS NULL OR h.id=%s::integer) GROUP BY p.number,h.name ORDER BY p.number""",(day,day,day,day,day,day,hall_id,hall_id)).fetchall()
 return render_template('reports.html',day=day,hall=hall,halls=halls,rows=rows,total=sum(r['revenue'] for r in rows))
@app.get('/booking/<int:rid>/card')
@login_required
def card(rid):
 with db() as c:
  row=c.execute("""SELECT b.*,cl.last_name||' '||cl.first_name AS client,cl.phone,p.number,h.name AS hall,st.last_name||' '||st.first_name AS employee,s.id AS session_id,s.starts_at AS game_start,s.ends_at AS game_end,session_cost(s.id) AS cost,pay.id AS payment_id,pay.paid_at,pay.amount,pay.method FROM bookings b JOIN clients cl ON cl.id=b.client_id JOIN computers p ON p.id=b.computer_id JOIN halls h ON h.id=p.hall_id JOIN staff st ON st.id=b.staff_id LEFT JOIN sessions s ON s.booking_id=b.id LEFT JOIN payments pay ON pay.session_id=s.id WHERE b.id=%s""",(rid,)).fetchone()
 if not row:abort(404)
 return render_template('card.html',row=row)
def expire_worker():
 while True:
  try:
   with db() as c:c.execute('SELECT finish_expired()')
  except Error:pass
  time.sleep(15)
if __name__=='__main__':
 threading.Thread(target=expire_worker,daemon=True).start()
 app.run(host='127.0.0.1',port=int(os.environ.get('PORT','5000')),debug=False)
