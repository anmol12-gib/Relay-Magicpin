"""Pure composition. No clock, network or mutable conversation state."""
import re

SCOPES = {
    'recall_due': {'recall_reminders'},
    'chronic_refill_due': {'refill_reminders'},
    'appointment_tomorrow': {'appointment_reminders'},
    'wedding_package_followup': {'bridal_package_followup'},
    'trial_followup': {'trial_followup', 'kids_program_updates'},
    'customer_lapsed_soft': {'winback_offers'},
    'customer_lapsed_hard': {'winback_offers'},
    'supply_alert': {'recall_alerts'},
}


def permitted(customer, kind):
    consent = customer.get('consent') or {}
    prefs = customer.get('preferences') or {}
    return bool(consent.get('opted_in_at') and not consent.get('revoked_at')
                and consent.get('opted_in', True) and prefs.get('reminder_opt_in', True)
                and prefs.get('channel', 'whatsapp').lower() == 'whatsapp'
                and SCOPES.get(kind, set()).intersection(consent.get('scope') or []))


def clean(value):
    return str(value or '').replace('_', ' ').strip()


def plan(category, merchant, trigger, customer=None):
    """Return a hook, one question and the follow-up promised by that question."""
    p = trigger.get('payload') or {}
    k = trigger['kind']
    perf = merchant.get('performance') or {}
    slug = category.get('slug')
    topic = dict(dentists='appointments', gyms='trial classes', restaurants='orders',
                 salons='bookings', pharmacies='refill enquiries').get(slug, 'enquiries')
    if customer and k == 'chronic_refill_due' and slug != 'pharmacies':
        return 'A quick check on your reminder preferences.', 'Keep receiving reminders? YES / STOP', 'Please confirm reminder preferences with the team.'
    if customer:
        slots = [s['label'] for s in (p.get('available_slots') or p.get('next_session_options') or []) if s.get('label')][:3]
        hook = {
            'recall_due': 'A reminder about your ' + (clean(p.get('service_due')) or 'next visit'),
            'chronic_refill_due': 'A private reminder to check your refill schedule',
            'appointment_tomorrow': 'A reminder about your upcoming appointment',
            'trial_followup': 'Thanks for trying a session with us',
            'wedding_package_followup': 'Following up on your bridal trial',
            'supply_alert': 'Please contact our pharmacist about a product alert',
        }.get(k, 'We’d love to welcome you back whenever you’re ready')
        for key, label in [('due_date','due'), ('trial_date','on'), ('wedding_date','for'),
                           ('appointment_iso','scheduled for'), ('last_refill','• last refill'),
                           ('days_since_last_visit','• days since your visit')]:
            if p.get(key):
                hook += f' {label} {p[key]}'
        hi = 'hi' in customer.get('identity',{}).get('language_pref','').lower()
        ask = 'Team se baat karni hai? YES / STOP' if hi else 'Would you like a call from the team? YES / STOP'
        if slots:
            ask = ('Kaunsa slot theek rahega? ' if hi else 'Which time works? ') + ' or '.join(slots) + ' (or STOP)'
        return hook + '.', ask, 'Please confirm your preferred time directly with the team. No booking or order has been placed.'
    ref = p.get('top_item_id') or p.get('digest_item_id') or p.get('alert_id')
    items = category.get('digest') or []
    item = next((i for i in items if i.get('id') == ref), {})
    if not ref and k.startswith('research') and items:
        item = items[0]
    if item and k != 'supply_alert':
        hook = f"{item['title']} ({item.get('source') or 'category digest'})."
        count = merchant.get('customer_aggregate',{}).get('high_risk_adult_count')
        if count and item.get('patient_segment') == 'high_risk_adults':
            hook += f' Your records flag {count} high-risk adults.'
        if p.get('credits'):
            hook += f" {p['credits']} credits, {clean(p.get('fee'))}."
        return hook, 'Want the key points? YES / STOP', ' '.join(filter(None,[item.get('summary') or hook,item.get('actionable'),item.get('source')]))
    if k == 'active_planning_intent':
        name = clean(p.get('intent_topic')) or topic
        steps = ('Set a minimum headcount, choose two menus and agree a delivery window.' if 'thali' in name
                 else 'Define age groups, confirm instructor capacity and collect guardian consent.' if 'kids' in name
                 else 'Choose a target group, capacity and start date.')
        return f'For {name}, start with a pilot. {steps}', 'How many places can you support?', f'Draft: Interested in our {name}? Reply with your preferred date and group size for availability.'
    if 'perf' in k:
        metric = clean(p.get('metric')) or 'views'
        delta = p.get('delta_pct', (perf.get('delta_7d') or {}).get(metric+'_pct'))
        if delta is not None:
            hook = f"{metric.title()} changed {delta:+.0%} over {p.get('window','7d')}."
            if p.get('is_expected_seasonal'):
                hook += ' This may be seasonal.'
            if p.get('likely_driver'):
                hook += ' Possible link: ' + clean(p['likely_driver']) + '.'
            return hook, 'Want a quick check? YES / STOP', f'Compare {metric} on matching weekdays, check listing hours and compare {topic} before changing spend.'
    if k == 'curious_ask_due':
        return f'Quick check on {topic} this week.', 'What are people asking for most?', 'Draft: Looking for our most requested option? Message us with your preferred time.'
    if k == 'renewal_due':
        sub = merchant.get('subscription',{})
        days = p.get('days_remaining',sub.get('days_remaining'))
        if days is not None:
            price = f" • ₹{p['renewal_amount']}" if p.get('renewal_amount') else ''
            return f"{p.get('plan') or sub.get('plan','Plan')}: {days} days left{price}.", 'Review before renewing? YES / STOP', f"Check actual {topic} against plan cost and confirm billing terms before approving payment."
    rows = {
        'supply_alert': ('{molecule} alert from {manufacturer}. Batches: {affected_batches}.','Check batch codes against the original notice and record the pharmacist’s review.'),
        'festival_upcoming': ('{festival} falls on {date}.','Draft: Planning ahead for {festival}? Ask us about our holiday hours and availability.'),
        'ipl_match_today': ('{match} at {venue} today.', 'Draft: Watching {match}? Message us for current pickup times before the game.'),
        'competitor_opened': ('{competitor_name} opened {distance_km} km away with {their_offer}.','Highlight one service you do well and a recent customer review before considering a price change.'),
        'review_theme_emerged': ('{occurrences_30d} mentions of “{theme}” in 30 days.', 'Draft: Thank you for flagging this. Could you share the visit details privately so we can investigate?'),
        'milestone_reached': ('{metric}: {value_now}, close to {milestone_value}.','Draft: Thanks for visiting. Would you share an honest review of your experience?'),
        'dormant_with_vera': ('It’s been {days_since_last_merchant_message} days since we spoke about {last_topic}.','Start by comparing profile views with calls over the same period.'),
        'gbp_unverified': ('Your Google Business Profile is marked unverified.', 'Open the business profile, check the address and select an available verification method. Never share your code.'),
        'winback_eligible': ('{lapsed_customers_added_since_expiry} more customers became inactive in {days_since_expiry} days since expiry.', 'Draft for opted-in customers: Ready to visit again? Reply with a day that suits you.'),
        'category_seasonal': ('{season} demand signals: {trends}.', 'Compare these trends with actual stock movement before adjusting orders.'),
    }
    if k in rows:
        try:
            data = {a: ', '.join(map(clean,b)) if isinstance(b,list) else clean(b) if isinstance(b,str) else b for a,b in p.items()}
            hook, detail = [s.format(**data) for s in rows[k]]
            return hook, 'Want a suggested next step? YES / STOP', detail
        except KeyError:
            pass
    if p.get('placeholder'):
        questions = {
            'competitor_opened': 'Which service should stand out in local searches?',
            'milestone_reached': 'Which target should we track next?',
            'festival_upcoming': 'Will you have special opening hours for the holidays?',
            'dormant_with_vera': 'Would you like to pick up our listing review?',
        }
        return (f"Your profile shows {perf['views']} views." if 'views' in perf else f'Quick check on {topic}.',
                questions.get(k, f'What would help with {topic} this week?'),
                f'Next step: update the listing with current hours and a clear contact for {topic}.')
    label = p.get('title') or p.get('headline') or clean(k)
    anchor = f"Your profile shows {perf['views']} views." if 'views' in perf else f'Let’s review {topic}.'
    return f'{label.capitalize()} • {anchor}', f'What would you like to improve about {topic}?', f'Next step: check your listed hours and make the process for {topic} clear.'


def compose(category, merchant, trigger, customer=None):
    hook, ask, _ = plan(category, merchant, trigger, customer)
    identity = merchant['identity']
    name = identity['name']
    recipient = identity.get('owner_first_name') or name
    if category.get('slug') == 'dentists' and name.startswith('Dr.') and not recipient.startswith('Dr'):
        recipient = 'Dr. ' + recipient
    intro = f"Hi {customer['identity']['name']}, {name} here." if customer else f'Hi {recipient}.'
    body = f'{intro} {hook} {ask}'
    for word in category.get('voice',{}).get('vocab_taboo',[]):
        if word:
            body = re.sub(re.escape(word), '', body, flags=re.I)
    kind = trigger['kind']
    return dict(body=body, cta='multi_choice_slot' if '(or STOP)' in ask else 'binary_yes_no' if 'YES' in ask else 'open_ended',
                send_as='merchant_on_behalf' if customer else 'vera',
                suppression_key=trigger.get('suppression_key') or trigger['id'],
                rationale=f"{clean(kind)} for {name}: {hook} {'Request a preference without confirming a transaction.' if customer else 'Offer one concrete follow-up.'}")
