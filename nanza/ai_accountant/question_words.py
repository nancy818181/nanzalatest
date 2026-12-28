"""2.9.157: the words of the assistant that name an expense, a time or an action - English, French, Arabic and Lebanese in Latin letters.

EXPENSES: subject -> (the first digits of its accounts in the Lebanese chart, its words). The words are looked for in the question and in the
names of the accounts, so an account opened under another number is found too."""
from __future__ import annotations

import calendar
import re
from datetime import date, timedelta

EXPENSES = {
    "electricity": (("62634",), ("electricity", "electric", "electricite", "edl", "kahraba", "kahrabe", "kahruba", "generator", "mowalled", "mwalled", "lighting", "كهرباء", "مولد")),
    "water": (("62633",), ("water", "eau", "mayy", "mayye", "moyy", "مياه")),
    "telephone and internet": (("62615",), ("telephone", "telephones", "phone", "phones", "telecom", "telecommunication", "internet", "telefon", "telefonet", "telephonet",
                                            "هاتف", "تلفون", "انترنت", "إنترنت", "اتصالات")),
    "maintenance": (("6262", "62635"), ("maintenance", "repair", "repairs", "entretien", "siyane", "siyene", "tasli7", "tasle7", "صيانة", "تصليح")),
    "insurance": (("6268",), ("insurance", "assurance", "assurances", "ta2min", "ta2meen", "tamin", "تأمين")),
    "advertising": (("62693",), ("advertising", "advertisement", "ads", "marketing", "publicite", "e3lenet", "e3lanet", "di3aye", "دعاية", "إعلان", "إعلانات")),
    "stationery": (("62694",), ("stationery", "office supplies", "papeterie", "fournitures de bureau", "2ertasiye", "2ortasiye", "kertasiye", "qirtasiye", "قرطاسية")),
    "legal and consulting": (("62653",), ("lawyer", "lawyers", "legal", "consultant", "consultants", "consulting", "audit fees", "avocat", "avocats", "honoraires", "mou7ami", "mo7ami",
                                          "محامي", "محامين", "استشارات")),
    "travel": (("62642",), ("travel", "hotel", "hotels", "voyage", "voyages", "deplacement", "safar", "سفر")),
    "bank charges": (("6739", "6736"), ("bank charges", "bank fees", "bank commission", "bank commissions", "frais bancaires", "commissions bancaires", "3moulet l bank", "3moulit l bank",
                                        "masarif l bank", "عمولات البنك", "عمولة البنك", "مصاريف البنك")),
    "transport": (("62611",), ("transport", "transportation", "shipping", "freight", "sha7en", "na2l", "naqel", "شحن", "نقل")),
    "entertainment": (("62641",), ("entertainment", "restaurant", "restaurants", "diyafe", "ضيافة")),
    "cleaning": (("62635",), ("cleaning", "nettoyage", "tandif", "تنظيف")),
    "training": (("62661",), ("training", "formation", "tadrib", "تدريب")),
    "subscriptions": (("62662",), ("subscription", "subscriptions", "abonnement", "abonnements", "ishtirak", "ishtirakat", "اشتراك", "اشتراكات")),
}
ACCOUNT_PREFIXES = {"fuel": ("626120001",), "rent": ("62631",), "salary": ("631",), **{name: prefixes for name, (prefixes, _words) in EXPENSES.items()}}

# "delete invoice S1", "me7e l fatoura", "saveli": the assistant reads, it never writes
ORDERS = ("delete", "remove", "cancel", "void", "post", "create", "add", "edit", "change", "modify", "update", "correct", "save", "pay", "transfer", "reverse", "close", "record", "enter",
          "supprime", "supprimer", "ajoute", "ajouter", "modifie", "modifier", "enregistre", "annule", "me7e", "m7e", "em7e", "shil", "sheel", "zid", "3adel", "3addel", "sajjel", "sajel",
          "ghayyer", "ghayer", "saker", "sakker", "elghe", "2elghe", "7awwel", "3mol", "3moul", "احذف", "امحي", "امسح", "أضف", "زيد", "عدل", "عدّل", "سجل", "سجّل", "رحل",
              "رحّل", "الغي", "ألغ", "ادفع", "حول")
FUTURE = ("next month", "next year", "next quarter", "next week", "tomorrow", "will be", "will we", "predict", "forecast", "l shaher l jeye", "shaher l jeye",
    "sene l jeye", "sene l jaye", "bokra", "ra7 nerba7",
          "mois prochain", "annee prochaine", "trimestre prochain", "demain", "الشهر القادم", "الشهر الجاي", "السنة القادمة", "السنة الجاي", "الشهر المقبل", "السنة المقبلة", "بكرا", "غدا")

INCOME_TAX = ("income tax", "corporate tax", "impot sur le revenu", "impot sur les benefices", "daribet l dakhel", "daribit l dakhel", "daribe 3al dakhel",
    "daribet dakhel", "ضريبة الدخل", "ضريبة الأرباح")
# words of a question that say nothing about what is asked: they never need an explanation
COMMON = """what which who whom whose when where why how much many the and for with from our ours you your are was were will would can could did does have has had this that these those
 is of in on at to by all any only just about give tell show list please need want know let see calculate compute compare compared comparison versus between against than and per each every
 company business office books book accounts account accounting ledger report reports amount amounts total totals sum value number figure figures money dollar dollars lbp usd eur lira currency lebanon
 year years month months monthly yearly annual quarter quarters quarterly week weeks weekly day days daily date today yesterday now current until till since end start beginning first second third
 fourth half semester last past previous next recent made make making paid pay payed payable receivable owed owing get got spend spending earn earned earning net gross posted invoice invoices bill
 bills document documents entry entries customer customers client clients supplier suppliers vendor vendors ours been being having before after during into over under still far date tax taxes due
 combien quel quelle quels quelles est sont les des une avec pour dans sur par nos notre avons avez nous vous donne donner montre montrer liste total montant somme annee annees mois trimestre
 trimestres semaine jour jours aujourd hier entre depuis jusqu fin debut premier premiere deuxieme troisieme quatrieme semestre dernier derniere derniers cette facture factures client clients
 fournisseur fournisseurs compte comptes societe entreprise argent dollars livres paye payes payer payee avons fait faire tout tous toutes net brut
 addeh adde addesh adesh adeh kam kamm shou shu shoo sho min men meen mein wen wayn weyn kif kifa lesh leish eza hiye huwe hal hayde haydi hayda haida kell kel kello kella majmou3 majmoo3
 taba3 taba3na taba3o ta3 ta3na 3ande 3anna 3andna 3ena lina 7asab hasab fiye fik fike bade badde baddi baddeh badna baddna baddo baddon nedfa3 nedfa3na dafa3 dafa3na dafa3et daf3een ndafa3
 3amel 3amelna 3melna 3am 3al 3ala 3an 3and 3andon 3ando m3 ma3 ma3na bayn bein ben kenet kenit ken kano sar saret serna sene sneen sinin shaher shahr shhour ashhor oshhor fasel fasl fsoul
 yom lyom lyoum yawm ayyem jem3a jom3a mbere7 bokra awal awwal 2awal ekher ekhir akher tene teni telet telit rebe3 rabe3 madi madye madiye lmadi jeye jaye hala2 halla2 la7ad la8eyet lahadd
 fatoura fetoura fwetir fawetir zboun zabeyen zbeyen mwarred mwarrid mwardin sherke sherket sherketna dollar lira lirat btefhamne btaref 3tine 3tini 3aref 2elle 2elli arrene farje farjine
 bel bil bal lal qaren karen 2aren mnel mnil w aw bas bass kamen kamena please svp merci akbar 2akbar aktar 2aktar
 كم قديش شو ما ماذا من مين متى وين كيف ليش هل هو هي هذا هذه هيدا هيدي كل مجموع اجمالي الاجمالي عند عنا عندنا على الى الي بين حتى لغاية منذ خلال سنة السنة سنين شهر الشهر اشهر فصل الفصل
 الربع ربع اليوم امس مبارح اسبوع الاول الثاني الثالث الرابع الاخير اخر الماضي الماضية الحالي الحالية لنا لنا علينا نحن دفعنا قبضنا ندفع بدنا بدو لازم فاتورة فواتير زبون الزبون زبائن مورد
 المورد موردين عميل العملاء شركة الشركة مبلغ المبالغ قيمة عدد دولار ليرة اعطني اعطيني فرجيني خبرني قارن مقارنة مع صار كان كانت يكون المدفوع المدفوعة المستحق """

_ORDINALS = ((1, r"first|1st|premier|1er|awal|awwal|2awal|الأول|الاول"), (2, r"second|2nd|deuxieme|2eme|tene|teni|tani|الثاني|التاني"),
             (3, r"third|3rd|troisieme|3eme|telet|telit|talet|الثالث|التالت"), (4, r"fourth|4th|quatrieme|4eme|rebe3|rabe3|rabi3|الرابع"))
_QUARTER = r"quarter|trimestre|fasl|fasel|faslel|robe3|الفصل|الربع|فصل"


def _end(year, month): return date(year, month, calendar.monthrange(year, month)[1])


def quarter_of(text):
    """The quarter named with a word: 'third quarter', 'l fasl l telet', 'الفصل الثالث', 'premier trimestre'."""
    for number, words in _ORDINALS:
        if re.search(rf"(?<!\w)(?:{words})\s(?:{_QUARTER})(?!\w)|(?:{_QUARTER})\s(?:l\s|el\s)?(?:{words})(?!\w)", text): return number
    return None


def _day(day, month, year): return date(int(year), int(month), int(day))


def exact_range(text, today):
    """Days written in the question: 'from 1/3/2026 to 15/3/2026', 'on 15-03-2026', 'today', 'last week', 'last 3 months', 'first half'."""
    written = re.findall(r"(?<!\d)(\d{1,2})[-/.](\d{1,2})[-/.](20\d{2})(?!\d)", text)
    try: days = sorted(_day(*item) for item in written)
    except ValueError: days = []
    if len(days) == 1:
        if re.search(r"(?<!\w)(?:since|from|depuis|min|من)(?!\w)", text): return "from that day", days[0], max(days[0], today)
        if re.search(r"(?<!\w)(?:until|till|up to|jusqu|la8eyet|lahadd|la7ad|لغاية|حتى)", text): return "to that day", date(days[0].year, 1, 1), days[0]
        return "that day", days[0], days[0]
    if len(days) == 2: return "chosen days", days[0], days[1]
    def has(*words): return any(re.search(rf"(?<!\w){word}(?!\w)", text) for word in words)
    if has("yesterday", "mbere7", "mbeere7", "embere7", "hier", "مبارح", "أمس", "امس"): return "yesterday", today - timedelta(days=1), today - timedelta(days=1)
    if has("today", "lyom", "l yom", "lyoum", "aujourd'hui", "اليوم"): return "today", today, today
    monday = today - timedelta(days=today.weekday())
    if has("last week", "previous week", "semaine derniere", "jem3a l madye", "jom3a l madye", "الأسبوع الماضي",
        "الاسبوع الماضي"): return "last week", monday - timedelta(days=7), monday - timedelta(days=1)
    if has("this week", "cette semaine", "hal jem3a", "hal jom3a", "هذا الأسبوع", "هالجمعة"): return "this week", monday, today
    match = re.search(r"(?:last|past|previous|e?kher|ekhir|derniers|آخر|اخر)\s(\d{1,2})\s(?:months?|ash?hor|osh?hor|shhour|mois|أشهر|اشهر|شهر)|(\d{1,2})\s(?:derniers\smois)", text)
    if match:
        count = int(match.group(1) or match.group(2)); index = today.year * 12 + today.month - count
        if 1 <= count <= 24: return f"last {count} months", date(index // 12, index % 12 + 1, 1), today
    half = re.search(r"(first|second|1st|2nd|premier|deuxieme)\s(?:half|semestre)|(?<!\w)[hs]([12])(?!\w)", text)
    if half:
        first = (half.group(1) or half.group(2)) in ("first", "1st", "premier", "1"); year = re.search(r"(?<!\d)(20\d{2})(?!\d)", text); year = int(year.group(1)) if year else today.year
        return ("first half", date(year, 1, 1), _end(year, 6)) if first else ("second half", date(year, 7, 1), _end(year, 12))
    return None
