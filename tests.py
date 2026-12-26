"""Интеграционные проверки на PostgreSQL с демонстрационными данными."""
from datetime import datetime,timedelta
from app import app,db
import re
from psycopg import Error
def bad(query,args=()):
 with db() as c:
  try:
   with c.transaction():
    c.execute(query,args)
  except Error as e:
   print('ОТКЛОНЕНО:', e.diag.message_primary)
   return
  raise AssertionError('База не отклонила: '+query)
def check():
 with db() as c:
  assert c.execute('SELECT session_cost(1) AS cost').fetchone()['cost']==270
  assert c.execute('SELECT count(*) n FROM information_schema.tables WHERE table_schema=\'public\' AND table_type=\'BASE TABLE\'').fetchone()['n']==7
  b=c.execute("SELECT * FROM bookings WHERE status='Оформлена' ORDER BY id LIMIT 1").fetchone()
 bad('INSERT INTO bookings(client_id,computer_id,staff_id,starts_at,ends_at,hourly_rate) VALUES (4,%s,1,%s,%s,180)',(b['computer_id'],b['starts_at'],b['ends_at']))
 bad('INSERT INTO bookings(client_id,computer_id,staff_id,starts_at,ends_at,hourly_rate) VALUES (%s,5,1,%s,%s,300)',(b['client_id'],b['starts_at'],b['ends_at']))
 bad('DELETE FROM clients WHERE id=1')
 bad("INSERT INTO payments(session_id,paid_at,method,amount) VALUES (3,'2026-12-12 16:20','Карта',1)")
 bad("INSERT INTO payments(session_id,paid_at,method,amount) VALUES (1,'2026-12-12 19:45','Карта',270)")
 bad('INSERT INTO bookings(client_id,computer_id,staff_id,starts_at,ends_at,hourly_rate) VALUES (4,3,1,%s,%s,180)',(b['starts_at'],b['ends_at']))
 bad("UPDATE sessions SET ends_at='2026-12-12 21:00' WHERE id=1")
 with app.test_client() as client:
  def token():
   with client.session_transaction() as s:return s['csrf']
  client.get('/login')
  assert client.post('/login',data={'csrf':token(),'login':'manager','password':'demo12345'}).status_code==302
  assert client.get('/').status_code==200
  for t in ('clients','staff','halls','computers','bookings','sessions','payments'):
   assert client.get('/table/'+t).status_code==200
   assert client.get('/table/'+t+'/new').status_code==200
   assert client.get('/table/'+t+'/1/edit').status_code==200
  def post(t,form,id=None):
   path='/table/'+t+('/'+str(id)+'/edit' if id else '/new')
   response=client.post(path,data=dict(form,csrf=token()),follow_redirects=True)
   assert 'Запись сохранена' in response.get_data(as_text=True),response.get_data(as_text=True)[:1500]
   with db() as c:return c.execute(f'SELECT max(id) id FROM {t}').fetchone()['id']
  def delete(t,i):
   response=client.post(f'/table/{t}/{i}/delete',data={'csrf':token()},follow_redirects=True)
   assert 'Запись удалена' in response.get_data(as_text=True)
  c=post('clients',{'last_name':'Тестов','first_name':'Тест','phone':'+79000000099'})
  post('clients',{'last_name':'Тестов','first_name':'Иван','phone':'+79000000099'},c)
  st=post('staff',{'last_name':'Тестов','first_name':'Тест','login':'test_user','password':'test12345','role':'Администратор','active':'on'})
  post('staff',{'last_name':'Тестов','first_name':'Тест2','login':'test_user','role':'Администратор','active':'on'},st)
  h=post('halls',{'name':'Тестовый','hourly_rate':'120'})
  post('halls',{'name':'Тестовый','hourly_rate':'150'},h)
  pc=post('computers',{'number':'999','hall_id':h,'status':'Исправен'})
  post('computers',{'number':'998','hall_id':h,'status':'Исправен'},pc)
  now=datetime.now().replace(second=0,microsecond=0)
  begin=now.strftime('%Y-%m-%dT%H:%M');end=(now+timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M')
  bk=post('bookings',{'client_id':c,'computer_id':pc,'staff_id':st,'starts_at':begin,'ends_at':end})
  post('bookings',{'client_id':c,'computer_id':pc,'staff_id':st,'starts_at':begin,'ends_at':end,'status':'Оформлена'},bk)
  # Insert a historical booking to exercise full CRUD on finished session/payment
  with db() as conn:
   past=conn.execute("""INSERT INTO bookings(client_id,computer_id,staff_id,created_at,starts_at,ends_at,hourly_rate,status)
    VALUES (%s,%s,%s,localtimestamp::date-interval '2 days',localtimestamp::date-interval '1 day 2 hours',localtimestamp::date-interval '1 day',150,'Завершена') RETURNING id""",(c,pc,st)).fetchone()['id']
  start=(datetime.combine(now.date(),datetime.min.time())-timedelta(days=1,hours=2)).strftime('%Y-%m-%dT%H:%M')
  finish=(datetime.combine(now.date(),datetime.min.time())-timedelta(days=1,hours=1)).strftime('%Y-%m-%dT%H:%M')
  se=post('sessions',{'booking_id':past,'starts_at':start,'ends_at':finish})
  post('sessions',{'booking_id':past,'starts_at':start,'ends_at':finish},se)
  pay=post('payments',{'session_id':se,'paid_at':finish,'method':'Карта','amount':'150'})
  post('payments',{'session_id':se,'paid_at':finish,'method':'Наличные','amount':'150'},pay)
  delete('payments',pay);delete('sessions',se);delete('bookings',past);delete('bookings',bk);delete('computers',pc);delete('halls',h);delete('staff',st);delete('clients',c)
  assert client.get('/reports?day=2026-12-12').status_code==200
  assert client.get('/booking/1/card').status_code==200
  response=client.post('/table/clients/1/delete',data={'csrf':token()},follow_redirects=True)
  assert 'Запись связана' in response.get_data(as_text=True)
 print('OK: 7 таблиц, CRUD всех таблиц, ограничения, вход, отчёт, карточка.')
if __name__=='__main__':check()
