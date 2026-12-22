"""Deterministic first-pass triage for JARVIS Watch; no Telegram calls or message sends."""
from dataclasses import dataclass
import math
@dataclass(frozen=True)
class WatchSignal:
    chat_id:str
    message_id:str
    incident_id:str
    kind:str # incident, blocked_decision, deadline, routine, unknown
    owner_required:bool
    urgent:bool
    can_be_handled_by_others:bool=False
    severity:int=0 # explicit source evidence only, 0..3
    minutes_to_deadline:float|None=None
    excluded_report:bool=False
    resolved:bool=False

def triage(signal:WatchSignal, allowed_chats:set[str]):
    if signal.chat_id not in allowed_chats or not signal.message_id or signal.excluded_report:
        return {"decision":"ignore","reason":"source_not_in_scope"}
    if signal.kind=="routine" or signal.resolved or signal.can_be_handled_by_others:
        return {"decision":"ignore","reason":"routine_resolved_or_delegable"}
    if not signal.owner_required:
        return {"decision":"review" if signal.kind=="unknown" and signal.urgent else "ignore","reason":"owner_action_not_confirmed"}
    near=signal.minutes_to_deadline is not None and isinstance(signal.minutes_to_deadline,(int,float)) and math.isfinite(signal.minutes_to_deadline) and 0<=signal.minutes_to_deadline<=60
    if (signal.kind=="incident" and signal.severity>=3) or (signal.kind=="blocked_decision" and signal.urgent) or (signal.kind=="deadline" and near):
        return {"decision":"candidate","reason":"urgent_owner_action","idempotency_key":"telegram:"+signal.chat_id+":"+signal.message_id,"incident_id":signal.incident_id}
    if signal.urgent or signal.kind=="unknown":
        return {"decision":"review","reason":"needs_context"}
    return {"decision":"ignore","reason":"no_urgent_signal"}

def incident_repeat(signal:WatchSignal,previous:WatchSignal|None):
    """Caller must also deduplicate message ID and verify confirmed notification delivery."""
    if previous is None or not previous.incident_id or previous.incident_id!=signal.incident_id or previous.chat_id!=signal.chat_id:return True
    if previous.message_id==signal.message_id:return False
    if signal.resolved:return False
    # Material worsening only; not just newer wording or another message.
    if signal.severity>previous.severity:return True
    old,new=previous.minutes_to_deadline,signal.minutes_to_deadline
    if isinstance(old,(int,float)) and isinstance(new,(int,float)) and math.isfinite(old) and math.isfinite(new) and old>15>=new>=0:return True
    return False
