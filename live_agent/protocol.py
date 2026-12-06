import json

def control(raw):
    if len(raw)>4096: raise ValueError('Control event too large')
    data=json.loads(raw)
    if not isinstance(data,dict) or data.get('type') not in {'session.stop','mic.mute','context.select','readback.completed'}: raise ValueError('Unsupported control event')
    return data

def pcm(data):
    if not data or len(data)>16384 or len(data)%2: raise ValueError('Invalid PCM16 frame')
    return data


def normalized_speech(text):
    import re
    numbers = dict(enumerate(['zero','one','two','three','four','five','six','seven','eight','nine','ten','eleven','twelve','thirteen','fourteen','fifteen','sixteen','seventeen','eighteen','nineteen','twenty']))
    for value, word in reversed(list(numbers.items())):
        text = re.sub(r'\b'+word+r'\b',str(value),text,flags=re.I)
    return re.sub(r'[\W_]+','',text.casefold())


def explicit_confirmation(text, proposal):
    """A bare yes or an opposite action cannot authorize the pending proposal."""
    import re
    text=text.casefold().replace('no discount','premium')
    numbers=['zero','one','two','three','four','five','six','seven','eight','nine','ten']
    for value, word in enumerate(numbers): text=re.sub(r'\b'+word+r'\b',str(value),text)
    if re.search(r'\b(?:no|not|don.t|cancel)\b|नहीं|मत',text): return False
    if not re.search(r'(?<!\d)'+str(proposal['campaign_id'])+r'(?!\d)',text): return False
    mentioned={action for action, pattern in {
        'create':r'\bcreate\b|draft|बनाओ',
        'approve':r'\bapprove\b|मंजूर',
        'reject':r'\breject\b|अस्वीकार',
        'premium':r'\bpremium\b|प्रीमियम',
        'edit':r'\bedit\b|\bchange\b|\bupdate\b|\brewrite\b|बदलो|बदलें',
    }.items() if re.search(pattern,text)}
    if mentioned and mentioned!={proposal['action']}: return False
    return bool(mentioned or re.search(r'\bconfirm\b|पुष्टि',text))
