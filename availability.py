"""Pure minute-resolution [start, end) occupancy for both schedulers."""
from planner import next_due


def times(row,start,end):
    """When the task is due. A repeating one comes back until end."""
    due=row['due']
    repeat='repeat' in row.keys() and row['repeat']
    if not repeat:
        return [due]
    if due<start:
        due=next_due(due,repeat,start-1)
    found=[]
    while due<end:
        found.append(due)
        due=next_due(due,repeat,due)
    return found


def windows(rows,start,end):
    blocks=[]
    points=[]
    for row in rows:
        if row['kind']!='task' or row['done'] or not row['due']:
            continue
        minutes=(row['effort']*(100-row['progress'])+99)//100+row['travel']+row['buffer']
        for due in times(row,start,end+minutes*60):
            if minutes:
                left=due//60*60-minutes*60
                right=(due+59)//60*60
            else:
                # A point reminder reserves its minute, not the hour preceding it.
                left=due//60*60
                right=left+60
                if start<=left<end:
                    points.append(left)
            if left<end and right>start:
                blocks.append((max(left,start),right))
    merged=[]
    for a,b in sorted(blocks):
        if merged and merged[-1][1]>=a:
            merged[-1][1]=max(merged[-1][1],b)
        else:
            merged.append([a,b])
    return merged,points


def latest(rows,now,deadline,minutes):
    earliest=(int(now)//60+1)*60
    blocks,_=windows(rows,earliest,deadline)
    end=deadline
    for a,b in reversed(blocks):
        if b<=end-minutes*60:
            break
        end=a
    start=end-minutes*60
    if start<earliest:
        raise ValueError('截止前没有足够的连续空档，请重新安排。')
    return start,end
