import re


def respond(state, merchant_message):
    msg = merchant_message.lower().strip()
    if re.search(r"\b(stop|unsubscribe|spam|remove me|opt out|don't message|band karo|do not contact)\b", msg):
        state['blocked'] = True
        return dict(action='end', rationale='Opt-out. Suppress future outreach.')
    if re.search('auto.?reply|automatic response|thank you for contacting|respond shortly|away message|currently unavailable', msg):
        return dict(action='end', rationale='Automated response. Avoid a reply loop.')
    if re.match(r'^(no|not interested|thanks|thank you|nahi|cancel)\b', msg):
        return dict(action='end', rationale='Respect the decline or close.')
    if re.search(r'\b(busy|later|tomorrow|baad mein|wait)\b', msg):
        return dict(action='wait', wait_seconds=86400 if 'tomorrow' in msg else 1800,
                    rationale='Pause as requested.')
    if state.get('customer'):
        slots = state.get('slots', [])
        choice = next((s for i,s in enumerate(slots,1) if msg == str(i) or s.lower() in msg), None)
        if choice:
            body = f'Your preference is {choice}. Please confirm with the team before visiting. This is not a reservation.'
        elif slots and not state.get('asked'):
            state['asked'] = True
            return dict(action='send', body='Which slot would you prefer? ' + ' or '.join(slots),
                        cta='multi_choice_slot', rationale='Clarify the preferred slot.')
        else:
            body = state['detail']
    elif 'price' in msg or 'cost' in msg or 'kitna' in msg:
        body = f"Listed renewal: ₹{state['price']}. Check billing terms before payment." if state.get('price') else 'I don’t have a verified price for that. Check the current listing before quoting it.'
    elif 'draft' in msg and state.get('research'):
        body = state['detail'] + ' Patient draft: Your recall interval depends on your dental history. Please ask the clinic which schedule suits you.'
    elif state.get('delivered'):
        return dict(action='end', rationale='The requested material has been provided.')
    else:
        body = state.get('detail','Next step: draft the announcement with the service, date and price, then confirm those details before publishing.')
        state['delivered'] = True
    return dict(action='send', body=body, cta='none', rationale='Answer directly without claiming an external action.')
