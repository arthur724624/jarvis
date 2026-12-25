"""Explicit, temporary Google Routes lookups. Never persist keys or locations."""
from datetime import datetime
import json
import math
import re
import threading
import time
import urllib.request as http


class NoRedirect(http.HTTPRedirectHandler):
    def redirect_request(self,*args):
        return None


def minutes(value):
    if not isinstance(value,str) or not re.fullmatch(r'\d{1,6}(?:\.\d+)?s',value):
        raise ValueError('行车时长无效。')
    return math.ceil(float(value[:-1])/60)


def drive(origin,destination,key):
    req=http.Request('https://routes.googleapis.com/directions/v2:computeRoutes',
        data=json.dumps(dict(origin={'address':origin},destination={'address':destination},
                             travelMode='DRIVE',routingPreference='TRAFFIC_AWARE')).encode(),
        headers={'Content-Type':'application/json','X-Goog-Api-Key':key,
                 'X-Goog-FieldMask':'routes.duration,routes.staticDuration'})
    try:
        with http.build_opener(NoRedirect()).open(req,timeout=10) as r:
            route=json.load(r)['routes'][0]
        return minutes(route['duration']),minutes(route['staticDuration'])
    except (OSError,KeyError,IndexError,TypeError,ValueError):
        raise ValueError('未取得实时路线，请核对地址、Routes API 和密钥。原始手动时间仍然有效。') from None


def calculate(trip,duration,normal):
    leave=trip['due']-60*(duration+trip['parking']+trip['walk']+trip['rain']+trip['buffer'])
    when=datetime.fromtimestamp(leave).strftime('%m月%d日 %H:%M')
    text=(f"Google Maps · 当前车程 {duration} 分钟，比常规多 {max(0,duration-normal)} 分钟。"
          f"停车 {trip['parking']}、步行 {trip['walk']}、天气 {trip['rain']}、个人预留 {trip['buffer']} 分钟。建议 {when} 出发。")
    return dict(leave=leave,minutes=duration,text=text)


class Trips:
    def __init__(self,entries):
        self.entries=entries
        self.watches={}
        self.lock=threading.Lock()

    def handle(self,d):
        op=d.get('op')
        ident=d.get('id')
        if op=='status':
            with self.lock:
                return dict(active=list(self.watches))
        if type(ident) is not int:
            raise ValueError('请先选择待办。')
        if op=='stop':
            with self.lock:
                self.watches.pop(ident,None)
            return dict(active=False)
        if op!='query' or d.get('confirmed') is not True:
            raise ValueError('需要确认联网查询。')
        row=next((x for x in self.entries() if x['id']==ident and x['kind']=='task' and not x['done']),None)
        if not row or not row['due'] or row['due']<=time.time():
            raise ValueError('请先设置未来的到达时间。')
        trip=dict(due=row['due'],buffer=row['buffer'])
        for field in ('origin','destination','key'):
            value=d.get(field)
            if not isinstance(value,str) or not 1<=len(value.strip())<=200 or any(ord(c)<32 for c in value):
                raise ValueError('请填写起点、目的地和本次使用的密钥。')
            trip[field]=value.strip()
        if not re.fullmatch(r'[A-Za-z0-9_-]{16,160}',trip['key']):
            raise ValueError('请检查 Google Routes 密钥。')
        for field in ('parking','walk','rain'):
            value=d.get(field,0)
            if type(value) is not int or not 0<=value<=180:
                raise ValueError('预留时长请填 0 到 180 的整数分钟。')
            trip[field]=value
        result=calculate(trip,*drive(trip['origin'],trip['destination'],trip['key']))
        now=time.time()
        watch=d.get('watch') is True and result['leave']>now
        with self.lock:
            self.watches.pop(ident,None)
            if watch:
                self.watches[ident]=dict(**trip,next=max(now+60,result['leave']-1800),left=3,leave=result['leave'])
        return dict(**result,active=watch)

    def tick(self,notify):
        with self.lock:
            if not self.watches:
                return
            items=list(self.watches.items())
        rows={r['id']:r for r in self.entries()}
        for ident,trip in items:
            now=time.time()
            row=rows.get(ident)
            if not row or row['done'] or row['due']!=trip['due'] or row['buffer']!=trip['buffer'] or now>=trip['due']:
                with self.lock:
                    if self.watches.get(ident) is trip:
                        self.watches.pop(ident)
                continue
            if now<trip['next'] and now<trip['leave']-300:
                continue
            message=''
            if trip['left'] and now>=trip['next']:
                trip['left']-=1
                try:
                    result=calculate(trip,*drive(trip['origin'],trip['destination'],trip['key']))
                    if result['leave']<=trip['leave']-300:
                        message=result['text']
                    trip['leave']=result['leave']
                except ValueError:
                    message='路线刷新失败，沿用上次估算，请自行核对。'
                    trip['left']=0
                trip['next']=now+600
            with self.lock:
                if self.watches.get(ident) is not trip:
                    continue
                if now>=trip['leave']-300:
                    message+=' 已到建议出发时间或将在五分钟内出发。'
                    self.watches.pop(ident)
            if message:
                notify(row['title']+' · '+message,'通勤建议')

    def loop(self,stop,notify):
        while not stop.wait(30):
            try:
                self.tick(notify)
            except (ValueError,OSError):
                continue
