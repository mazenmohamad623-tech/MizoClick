"""Deterministic command lane for typed and spoken commands. Never calls the model."""
import re

APPS = {'vs code': 'vscode', 'vscode': 'vscode', 'visual studio code': 'vscode', 'في اس كود': 'vscode',
        'فيجوال ستوديو كود': 'vscode', 'notepad': 'notepad', 'المفكره': 'notepad', 'مفكره': 'notepad',
        'نوت باد': 'notepad', 'النوت باد': 'notepad', 'calculator': 'calculator', 'الحاسبه': 'calculator',
        'حاسبه': 'calculator', 'الاله الحاسبه': 'calculator', 'اله الحاسبه': 'calculator'}
ALIASES = {'desktop': 'Desktop', 'documents': 'Documents', 'downloads': 'Downloads',
           'سطح المكتب': 'Desktop', 'الديسكتوب': 'Desktop', 'ديسكتوب': 'Desktop',
           'المستندات': 'Documents', 'مستنداتي': 'Documents', 'التنزيلات': 'Downloads',
           'التحميلات': 'Downloads', 'الداونلود': 'Downloads', 'الداونلودز': 'Downloads'}
NUMBERS = {'صفر': 0, 'عشره': 10, 'عشرين': 20, 'ثلاثين': 30, 'تلاتين': 30, 'اربعين': 40, 'خمسين': 50,
           'ستين': 60, 'سبعين': 70, 'ثمانين': 80, 'تمانين': 80, 'تسعين': 90, 'ميه': 100, 'مئه': 100}
OPEN = r'(?:open|launch|افتحلي|افتحلنا|افتح لي|افتح|فتحلي|فتح لي|شغلي|شغلنا|شغل لي|شغل)'
FILLER_START = r'^(?:(?:يا )?(?:ميزو ?كليك|ميزوكليك|ميزو)|mizo ?click|please|لو سمحت|من فضلك|هلق|بليز) '
FILLER_END = r' (?:please|لو سمحت|من فضلك|هلق|بليز|اذا بتريد)$'
_LETTERS = str.maketrans('أإآٱىة٠١٢٣٤٥٦٧٨٩', 'اااايه0123456789')


def normalize(text):
    """Fold spelling variants and punctuation that speech recognition adds."""
    t = re.sub(r'[\u064b-\u0652\u0640\u0670]', '', text).translate(_LETTERS).casefold()
    t = re.sub(r'[،,.!؟?؛;:"«»\-]+', ' ', t)
    t = re.sub(r'\s+', ' ', t).strip()
    previous = None
    while t != previous:
        previous = t
        t = re.sub(FILLER_END, '', re.sub(FILLER_START, '', t))
    return t


def parse(text):
    """Return (tool_name, args) for an exact known command, else None."""
    raw = re.sub(r'\s+', ' ', text.strip().strip('.!؟?،')).casefold()
    m = re.fullmatch(r'(?:open|افتح|افتحلي|افتح لي) (?:folder|مجلد) (desktop|documents|downloads)/(.+)', raw)
    if m:
        return 'open_folder', {'path': m.group(1).capitalize() + '/' + m.group(2)}
    t = normalize(text)
    if re.fullmatch(r'organi[sz]e (?:my |the )?desktop|(?:رتب|رتبي|رتبلي|رتبيلي|رتب لي|رتبي لي|نظم|نظملي|نظم لي) '
                    r'(?:سطح المكتب|الديسكتوب|ديسكتوب)', t):
        return 'organize_desktop', {}
    if re.fullmatch(r'mute|(?:اكتم|كتم|سكر|طفي|وقف) الصوت', t):
        return 'set_mute', {'muted': True}
    if re.fullmatch(r'unmute|(?:الغ|الغي|الغاء) الكتم|(?:رجع|شغل|افتح) الصوت', t):
        return 'set_mute', {'muted': False}
    value = r'(\d{1,3}|' + '|'.join(NUMBERS) + r')'
    m = re.fullmatch(r'(?:(?:set |turn )?(?:the )?volume(?: to)?|(?:(?:حط|خلي|اجعل|ارفع|علي|وطي|نزل) )?(?:ال)?صوت'
                     r'(?: (?:علي|عل|ع|الي|لل))?) ' + value + r'(?: ?%| بالميه| بالمئه| percent)?', t)
    if m:
        v = m.group(1)
        return 'set_volume', {'percent': NUMBERS[v] if v in NUMBERS else int(v)}
    m = re.fullmatch(OPEN + r' (?:(?:برنامج|تطبيق|مجلد|فولدر|the) )?(.+?)(?: folder)?', t)
    if m:
        name = re.sub(r'^لل', 'ال', m.group(1))  # speech often hears "افتحلي التنزيلات" as "افتح للتنزيلات"
        if name in APPS:
            return 'open_app', {'name': APPS[name]}
        if name in ALIASES:
            return 'open_folder', {'path': ALIASES[name]}
    if re.fullmatch(r'(?:take (?:a )?)?screenshot|capture screen|(?:(?:خد|خذ|اعمل) )?(?:لقطه شاشه|سكرين شوت)|'
                    r'(?:صور|صورلي|صور لي) الشاشه', t):
        return 'capture_screen', {}
    return None
