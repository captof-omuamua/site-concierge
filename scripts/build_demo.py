"""Generate demo_site/*.html (the fictional Harbor Dental Studio). Dev tool; the output is committed.

Run: uv run python scripts/build_demo.py
"""
from __future__ import annotations

from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "demo_site"

NAV = [
    ("index.html", "Home"), ("services.html", "Services"), ("prices.html", "Prices"), ("hours-location.html", "Hours"),
    ("insurance.html", "Insurance"), ("team.html", "Team"), ("faq.html", "FAQ"), ("policies.html", "Policies"), ("contact.html", "Contact"),
]

LAYOUT = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light">
<title>{title} | Harbor Dental Studio</title>
<meta name="description" content="{desc}">
<link rel="stylesheet" href="/static/fonts.css">
<link rel="stylesheet" href="/demo-site/assets/site.css">
</head>
<body>
<header class="topbar">
<div class="wrap">
<a class="brand" href="/demo-site/"><b>Harbor Dental Studio</b><span>Marlow Bay &middot; Family &amp; cosmetic dentistry</span></a>
<nav aria-label="Main"><ul>
{nav}
</ul></nav>
</div>
</header>
<main>
{body}
</main>
<footer class="site-foot">
<div class="wrap">
<div><p><strong>Harbor Dental Studio</strong></p><p>48 Quay Street, Suite 2<br>Marlow Bay, OR 97999</p></div>
<div><p class="label">Call</p><p class="mono">(503) 555-0142</p><p>hello@harbordental.example</p></div>
<div><p class="label">Hours</p><p>Mon&ndash;Thu 8&ndash;5<br>Fri 8&ndash;2 &middot; Sat by schedule</p></div>
<p class="fiction">Harbor Dental Studio is a fictional business invented for the site-concierge demo. Nothing here is real dental or financial advice.</p>
</div>
</footer>
<script src="/widget.js" data-site="demo" data-deeplink="ask" defer></script>
</body>
</html>
"""


def page(slug: str, title: str, desc: str, body: str) -> None:
    nav = "\n".join(
        f'<li><a href="/demo-site/{href}"{" aria-current=page" if href == slug else ""}>{label}</a></li>' for href, label in NAV
    )
    (OUT / slug).write_text(LAYOUT.format(title=title, desc=desc, nav=nav, body=body), encoding="utf-8")


def head(label: str, h1: str, lede: str) -> str:
    return f'<div class="page-head"><div class="wrap"><p class="label">{label}</p><h1>{h1}</h1><p>{lede}</p></div></div>\n<div class="wrap">\n'


END = "</div>"

# ----------------------------------------------------------------------------------------------- home
page("index.html", "Family and cosmetic dentistry in Marlow Bay", "Harbor Dental Studio: unhurried family and cosmetic dentistry on Quay Street, Marlow Bay.", """
<section class="hero"><div class="wrap">
<div>
<p class="label">Marlow Bay &middot; Since 2012</p>
<h1>Careful, unhurried dentistry on Quay Street.</h1>
<p class="lede">Harbor Dental Studio is a small, independent practice for adults and children. We keep appointments long enough to explain what we see, and we put every price in writing before treatment starts.</p>
<div class="btns"><a class="btn" href="/demo-site/contact.html">Request an appointment</a><a class="btn ghost" href="/demo-site/prices.html">See our prices</a></div>
</div>
<div class="card">
<h3>Opening hours</h3>
<dl class="hours">
<dt>Monday &ndash; Thursday</dt><dd>8:00 am &ndash; 5:00 pm</dd>
<dt>Friday</dt><dd>8:00 am &ndash; 2:00 pm</dd>
<dt>Saturday</dt><dd>9:00 am &ndash; 1:00 pm*</dd>
<dt>Sunday</dt><dd>Closed</dd>
</dl>
<p style="font-size:13.5px;color:#3a4766;margin:16px 0 0">*First and third Saturday of each month. We are accepting new patients.</p>
</div>
</div></section>
<div class="wrap">
<section>
<p class="label" style="margin-top:56px">What we do</p>
<div class="cols">
<div class="card"><h3>Check-ups and cleanings</h3><p>Exams, X-rays, cleanings, fluoride and sealants for every age from two years up.</p></div>
<div class="card"><h3>Restorative care</h3><p>Tooth-coloured fillings, porcelain crowns, simple extractions and night guards.</p></div>
<div class="card"><h3>Cosmetic dentistry</h3><p>Whitening, bonding, porcelain veneers and clear aligners, planned with you.</p></div>
</div>
</section>
<section>
<h2>A practice you can read the price list of</h2>
<p>Most dental offices will not tell you what a filling costs until you are in the chair. We publish our fees on the <a href="/demo-site/prices.html">prices page</a>, we give a written estimate for anything over $300, and we file insurance claims for you. If you do not have insurance, the <a href="/demo-site/insurance.html">Harbor Smile Plan</a> covers two cleanings and exams a year for $29 a month.</p>
<p>Not sure where to start? Read the <a href="/demo-site/faq.html">frequently asked questions</a>, or call us on (503) 555-0142.</p>
</section>
""" + END)

# ----------------------------------------------------------------------------------------------- services
page("services.html", "Services", "General, restorative and cosmetic dental services at Harbor Dental Studio, including children's dentistry.", head(
    "Services", "What we treat, and how", "Everything below is done in our Quay Street office unless we say we refer it out.") + """
<section>
<h2>General dentistry</h2>
<h3>Check-ups and cleanings</h3>
<p>A routine visit includes a full exam, a cleaning with our hygienists, and X-rays when they are due, usually once a year. We recommend a visit every six months; patients with gum disease may need to come every three or four months.</p>
<h3>Fillings</h3>
<p>We use tooth-coloured composite resin for all fillings. We do not place silver amalgam fillings, and we can replace existing amalgam ones if you ask.</p>
<h3>Sealants and fluoride</h3>
<p>Sealants protect the chewing surfaces of children's back teeth. Fluoride treatment is offered at every child visit and to adults who are prone to cavities.</p>
<h3>Gum care</h3>
<p>Deep cleaning (scaling and root planing) treats early to moderate gum disease, one side of the mouth at a time, with local anaesthetic. Most patients need two visits.</p>
</section>
<section>
<h2>Restorative dentistry</h2>
<h3>Crowns</h3>
<p>Our porcelain crowns are made by a local dental laboratory and take two visits about two weeks apart. We do not offer same-day crowns. A temporary crown protects the tooth in between.</p>
<h3>Extractions</h3>
<p>We perform simple extractions in the office. Surgical removal of impacted wisdom teeth is referred to an oral surgeon we work with in Marlow Bay, and we send your X-rays ahead.</p>
<h3>Root canals</h3>
<p>Root canal treatment is referred to an endodontist, Dr. Aoife Brennan, whose office is a five-minute walk away. We coordinate your records and finish the crown afterwards.</p>
<h3>Night guards</h3>
<p>If you grind your teeth, we make a custom night guard from impressions taken in the office. It is ready in about ten days.</p>
</section>
<section>
<h2>Cosmetic dentistry</h2>
<h3>Teeth whitening</h3>
<p>In-office whitening takes about 75 minutes and usually lightens teeth by several shades. Take-home trays are made to fit your teeth and are used for one to two weeks. Some sensitivity for a day or two is normal.</p>
<h3>Bonding and veneers</h3>
<p>Composite bonding repairs small chips and gaps in a single visit. Porcelain veneers take two visits and we show you a mock-up before anything is permanent.</p>
<h3>Clear aligners</h3>
<p>We offer clear aligner treatment for mild to moderate crowding and spacing. The consultation is free and includes a digital scan. We do not provide traditional metal braces.</p>
</section>
<section>
<h2>Children&rsquo;s dentistry</h2>
<p>We see children from age two. The first visit is a short, gentle introduction: a ride in the chair, a count of the teeth, and a cleaning if your child is comfortable. We recommend a first visit by their first birthday or when the first tooth appears if you would like advice earlier, and regular visits every six months from there.</p>
</section>
""" + END)

# ----------------------------------------------------------------------------------------------- prices
page("prices.html", "Prices", "Published fees for check-ups, cleanings, fillings, crowns and cosmetic work at Harbor Dental Studio.", head(
    "Prices", "Our fees, in writing", "These are our standard fees in US dollars for patients without insurance. Insured patients usually pay less; see the insurance page.") + """
<section>
<h2>Check-ups and cleanings</h2>
<table>
<tr><th>Service</th><th>Fee</th></tr>
<tr><td>New patient visit (exam, full X-rays and cleaning)</td><td>$189</td></tr>
<tr><td>Routine adult cleaning</td><td>$115</td></tr>
<tr><td>Periodic exam</td><td>$55</td></tr>
<tr><td>Bitewing X-rays (set of four)</td><td>$48</td></tr>
<tr><td>Full-mouth X-rays</td><td>$98</td></tr>
<tr><td>Child cleaning and exam (under 13)</td><td>$95</td></tr>
<tr><td>Fluoride treatment</td><td>$35</td></tr>
<tr><td>Dental sealant, per tooth</td><td>$45</td></tr>
<tr><td>Emergency exam</td><td>$85</td></tr>
</table>
</section>
<section>
<h2>Fillings and gum care</h2>
<table>
<tr><th>Service</th><th>Fee</th></tr>
<tr><td>Tooth-coloured filling, one surface</td><td>$175</td></tr>
<tr><td>Tooth-coloured filling, two surfaces</td><td>$230</td></tr>
<tr><td>Tooth-coloured filling, three or more surfaces</td><td>$290</td></tr>
<tr><td>Deep cleaning (scaling and root planing), per quadrant</td><td>$245</td></tr>
<tr><td>Simple extraction</td><td>$210</td></tr>
</table>
</section>
<section>
<h2>Crowns and appliances</h2>
<table>
<tr><th>Service</th><th>Fee</th></tr>
<tr><td>Porcelain crown</td><td>$1,290</td></tr>
<tr><td>Custom night guard</td><td>$425</td></tr>
</table>
</section>
<section>
<h2>Cosmetic</h2>
<table>
<tr><th>Service</th><th>Fee</th></tr>
<tr><td>In-office teeth whitening</td><td>$450</td></tr>
<tr><td>Take-home whitening trays</td><td>$290</td></tr>
<tr><td>Composite bonding, per tooth</td><td>$260</td></tr>
<tr><td>Porcelain veneer, per tooth</td><td>$1,450</td></tr>
<tr><td>Clear aligner consultation and scan</td><td>Free</td></tr>
<tr><td>Clear aligner treatment (full course)</td><td>$3,400 &ndash; $5,200</td></tr>
</table>
<div class="note-box"><p>We give a written estimate before any treatment that costs more than $300. Fees are reviewed each January and are guaranteed for any treatment plan we have already given you in writing for 90 days.</p></div>
</section>
""" + END)

# ----------------------------------------------------------------------------------------------- hours
page("hours-location.html", "Hours and location", "Opening hours, address, parking and directions for Harbor Dental Studio in Marlow Bay.", head(
    "Hours &amp; location", "Find us on Quay Street", "Two minutes from the Marlow Bay ferry terminal, with free parking behind the building.") + """
<section>
<h2>Opening hours</h2>
<table>
<tr><th>Day</th><th>Hours</th></tr>
<tr><td>Monday &ndash; Thursday</td><td>8:00 am &ndash; 5:00 pm</td></tr>
<tr><td>Friday</td><td>8:00 am &ndash; 2:00 pm</td></tr>
<tr><td>Saturday</td><td>9:00 am &ndash; 1:00 pm</td></tr>
<tr><td>Sunday</td><td>Closed</td></tr>
</table>
<p>We are open on Saturdays only on the first and third Saturday of each month. The phones and the front desk close for lunch from 12:30 to 1:30 pm, Monday to Thursday. We are closed on public holidays, and on the Friday after Thanksgiving.</p>
</section>
<section>
<h2>Dental emergencies after hours</h2>
<p>If you have severe pain, swelling, or a knocked-out tooth outside opening hours, call (503) 555-0142 and choose option 2. The on-call dentist returns emergency calls within 60 minutes. For trouble breathing or swallowing, or heavy bleeding that does not stop, go to the Marlow Bay General Hospital emergency department or call 911.</p>
</section>
<section>
<h2>Address</h2>
<p>48 Quay Street, Suite 2, Marlow Bay, OR 97999. We are on the ground floor, on the corner of Quay Street and Third Avenue, next to the bakery.</p>
<h2>Parking and getting here</h2>
<ul class="plain">
<li>Free parking in the lot behind the building, entered from Third Avenue. It has four spaces reserved for patients.</li>
<li>Street parking on Quay Street is limited to two hours.</li>
<li>Bus 14 stops at Quay Street and Third Avenue, outside our door. The ferry terminal is a three-minute walk.</li>
<li>The office is step-free from the street, and our restroom is wheelchair accessible.</li>
</ul>
</section>
""" + END)

# ----------------------------------------------------------------------------------------------- insurance
page("insurance.html", "Insurance and payment", "Dental insurance plans we accept, payment options, financing and the Harbor Smile membership plan.", head(
    "Insurance &amp; payment", "Using your insurance, or not having any", "We file claims for you and tell you what to expect before you pay.") + """
<section>
<h2>Plans we are in network with</h2>
<p>We are in network with Delta Dental PPO, MetLife PPO and Cigna Dental PPO. In-network fees are set by your plan, so you pay your plan&rsquo;s negotiated rate rather than the fees on our price list.</p>
<h2>Other insurance</h2>
<p>If your plan is not listed, we can still see you. We file the claim as an out-of-network provider and you pay at your visit; your insurer reimburses you directly. We do not currently accept Medicaid or CHIP.</p>
<h2>Estimates and billing</h2>
<p>Our insurance coordinator, Lena Fischer, checks your benefits before treatment and gives you a written estimate. Payment of your portion is due at the time of the visit. If your insurer pays less than estimated, we will send a statement and you have 30 days to pay the difference.</p>
</section>
<section>
<h2>Paying without insurance: the Harbor Smile Plan</h2>
<p>Our in-house membership plan costs $29 a month for adults and $19 a month for children under 13. It includes two exams, two cleanings and one set of bitewing X-rays every year, plus 15% off all other treatment. There is no enrolment fee, no waiting period and no annual maximum.</p>
</section>
<section>
<h2>Ways to pay</h2>
<ul class="plain">
<li>We accept Visa, Mastercard, American Express, debit cards, cash and checks.</li>
<li>HSA and FSA cards are welcome.</li>
<li>CareCredit financing is available: 0% interest for 6 or 12 months on treatment over $500, subject to approval.</li>
<li>Paying in cash or by check on the day of treatment earns a 5% discount on treatment that insurance does not cover.</li>
</ul>
</section>
""" + END)

# ----------------------------------------------------------------------------------------------- team
page("team.html", "Our team", "Meet the dentists, hygienists and staff at Harbor Dental Studio.", head(
    "Team", "The people you will meet", "Six people, most of whom have worked together for more than five years.") + """
<section>
<div class="people">
<div class="card"><h3>Dr. Maya Okafor, DDS</h3><p class="role">Founder &amp; lead dentist</p><p>Maya opened the practice in 2012 after eight years in community clinics. She treats adults and children and has a particular interest in helping nervous patients feel in control of their visit. She sees patients Monday to Thursday.</p></div>
<div class="card"><h3>Dr. Daniel Reyes, DMD</h3><p class="role">Associate dentist</p><p>Daniel joined in 2018 and leads our restorative and cosmetic work: crowns, veneers, bonding and clear aligners. He sees patients Tuesday to Friday and on Saturdays when we are open.</p></div>
<div class="card"><h3>Priya Nair, RDH</h3><p class="role">Dental hygienist</p><p>Priya has been a hygienist for fourteen years and runs our gum-care programme. She is the person to ask about flossing technique, and she has strong opinions on electric toothbrushes.</p></div>
<div class="card"><h3>Tom Hendry, RDH</h3><p class="role">Dental hygienist</p><p>Tom looks after most of our children&rsquo;s cleanings and sealants. He is on the schedule Monday, Wednesday and Friday.</p></div>
<div class="card"><h3>Lena Fischer</h3><p class="role">Office manager &amp; insurance coordinator</p><p>Lena handles scheduling, benefits checks, written estimates and billing questions. Call or email her if a statement does not look right.</p></div>
<div class="card"><h3>Marcus Bell</h3><p class="role">Dental assistant</p><p>Marcus assists chairside, takes X-rays and makes the temporary crowns. He also makes the coffee in the waiting room.</p></div>
</div>
</section>
""" + END)

# ----------------------------------------------------------------------------------------------- faq
def qa(q: str, a: str) -> str:
    return f"<details><summary>{q}</summary><p>{a}</p></details>\n"


page("faq.html", "FAQ", "Answers to common questions about first visits, X-rays, emergencies, whitening and children's dentistry.", head(
    "FAQ", "Frequently asked questions", "If you cannot find your question here, ask the assistant or call us.") + "<section>\n" +
    qa("Are you accepting new patients?", "Yes. We are currently accepting new adult and child patients, and new patients can usually be seen within two weeks.") +
    qa("How long does a first visit take?", "Plan on 60 to 75 minutes. We take X-rays, do a full exam and a cleaning, and then talk through what we found and what, if anything, needs treatment. Please arrive ten minutes early to complete forms, or fill them in online beforehand.") +
    qa("What should I bring to my first appointment?", "Bring a photo ID, your insurance card, and a list of any medications you take. If you have recent dental X-rays from another office, ask them to send them to hello@harbordental.example.") +
    qa("How often should I have a cleaning?", "Every six months for most people. If you have gum disease, we may suggest every three or four months.") +
    qa("Are dental X-rays safe?", "Yes. We use digital X-rays, which use far less radiation than film. A set of four bitewing X-rays is about the same as a day of natural background radiation. We take them about once a year, and we do not take X-rays during pregnancy unless there is an urgent problem.") +
    qa("What should I do if a tooth is knocked out?", "Hold it by the crown, not the root. If it is dirty, rinse it briefly in milk or water, then try to put it back into the socket, or keep it in a cup of milk. Call us right away on (503) 555-0142: a tooth has the best chance of being saved if it is seen within 60 minutes.") +
    qa("Is whitening going to make my teeth sensitive?", "Some people notice sensitivity for a day or two after whitening. We can give you a desensitising gel, and take-home trays let you whiten more slowly if you are prone to it. Whitening does not work on crowns, veneers or fillings.") +
    qa("How long does a crown take?", "Two visits about two weeks apart. At the first we prepare the tooth and fit a temporary crown, and at the second we fit the porcelain crown made by the laboratory.") +
    qa("What if I am anxious about the dentist?", "Tell us when you book. We schedule you at a quiet time of day, explain each step before we do it, and agree a hand signal so you can pause at any moment. You are welcome to bring headphones.") +
    qa("When should my child first see a dentist?", "We suggest a first visit around the first birthday or when the first tooth appears. We treat children from age two, and a first visit is usually short and play-based.") +
    qa("Do you offer payment plans?", "We offer CareCredit financing at 0% interest for 6 or 12 months on treatment over $500, and the Harbor Smile Plan for patients without insurance.") +
    qa("Do you have a parking lot?", "Yes, a free lot behind the building, entered from Third Avenue. There are four spaces reserved for patients.") +
    "</section>\n" + END)

# ----------------------------------------------------------------------------------------------- policies
page("policies.html", "Policies", "Cancellation, late arrival, payment, privacy, records and guarantee policies at Harbor Dental Studio.", head(
    "Policies", "How we run the practice", "The short, plain-language version of our rules.") + """
<section>
<h2>Cancellations and missed appointments</h2>
<p>Please give us at least 24 hours&rsquo; notice if you need to cancel or reschedule, by phone or email. A visit cancelled with less than 24 hours&rsquo; notice, or missed entirely, carries a fee of $50 for check-ups and cleanings and $100 for appointments longer than 60 minutes. The first late cancellation is always waived.</p>
<h2>Late arrivals</h2>
<p>If you arrive more than 15 minutes after your appointment time, we may need to shorten the visit or reschedule so that we do not run late for the next patient.</p>
<h2>Children and guardians</h2>
<p>A parent or legal guardian must come to a patient&rsquo;s first visit if they are under 18, and must stay in the office for children under 13.</p>
</section>
<section>
<h2>Emergency appointments</h2>
<p>Existing patients with a dental emergency are seen the same day. Call before 10 am if you can. New patients with an emergency are seen on a first-come basis and pay the $85 emergency exam fee.</p>
<h2>Our guarantee</h2>
<p>Fillings carry a one-year guarantee and crowns a five-year guarantee against failure caused by our workmanship. The guarantee does not cover damage from accidents or from grinding when a patient has declined a night guard.</p>
</section>
<section>
<h2>Privacy and records</h2>
<p>We follow HIPAA and never sell patient information. You can ask for a copy of your records at any time; we provide an electronic copy free of charge within 5 business days and a paper copy for a $15 fee. We send appointment reminders by text or email, and you can opt out of them at any time.</p>
<h2>Refunds</h2>
<p>If you are unhappy with your treatment, tell us within 30 days and we will fix it or refund the fee for that item. Membership plan fees can be cancelled at any time and are not refunded for the current month.</p>
</section>
""" + END)

# ----------------------------------------------------------------------------------------------- contact
page("contact.html", "Contact", "Phone, email and address for Harbor Dental Studio, and how to request an appointment.", head(
    "Contact", "Get in touch", "The fastest way to book is to call; email works too.") + """
<section>
<h2>Phone and email</h2>
<table>
<tr><th>Channel</th><th>Detail</th></tr>
<tr><td>Phone (front desk)</td><td>(503) 555-0142</td></tr>
<tr><td>After-hours emergencies (option 2)</td><td>(503) 555-0142</td></tr>
<tr><td>Email</td><td>hello@harbordental.example</td></tr>
<tr><td>Insurance questions: Lena Fischer</td><td>billing@harbordental.example</td></tr>
</table>
<p>We answer email within one business day. Please do not include sensitive medical details in an email; call us instead. We do not have a text-message booking line.</p>
<h2>Booking an appointment</h2>
<p>Call us during opening hours, or send the request form below with your preferred days and a phone number. We will call you back within one business day to confirm a time. We are currently accepting new patients.</p>
<form class="contact" onsubmit="return false" data-concierge="ignore">
<label>Your name<input type="text" autocomplete="name"></label>
<label>Phone or email<input type="text"></label>
<label>What would you like to see us about?<textarea rows="3"></textarea></label>
<button class="btn" type="submit">Send request</button>
</form>
<p style="font-size:13.5px;color:#3a4766;margin-top:12px">This form is a static placeholder in the demo; it does not send anything.</p>
</section>
<section>
<h2>Visit</h2>
<p>48 Quay Street, Suite 2, Marlow Bay, OR 97999. See <a href="/demo-site/hours-location.html">hours and location</a> for parking and directions.</p>
</section>
""" + END)

print("built", len(list(OUT.glob("*.html"))), "pages")
