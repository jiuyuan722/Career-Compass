"""Explicit job constraints, independent of resume evidence ranking."""
import re
from datetime import datetime, timedelta, timezone

BEIJING_TZ = timezone(timedelta(hours=8))

from app.modules.jobs.roles import position_matches

EDUCATION = {'中专': 1, '高中': 1, '大专': 2, '专科': 2, '本科': 3, '学士': 3, '硕士': 4, '博士': 5}


def education_matches(requirement, candidate):
    text = (requirement or '').strip()
    if text in {'不限', '学历不限', '无学历要求', '无要求'}:
        return True
    levels = [level for name, level in EDUCATION.items() if name in text]
    return bool(levels) and EDUCATION[candidate] >= min(levels)


def monthly_salary_floor(value):
    text = re.sub(r'\s|,|，', '', value or '').lower()
    # Do not invent month/day conversions or treat a negotiable amount as a floor.
    if any(term in text for term in ('年', '天', '日', '时', '面议', '以下', '以内', '至多')):
        return None
    match = re.fullmatch(r'(\d+(?:\.\d+)?)([k千万]?)(?:[-~～—–至](\d+(?:\.\d+)?)([k千万]?))?(?:元)?(?:/(?:月)|每月|月薪)?(?:以上|起)?(?:[·＊*]\d+薪)?', text)
    if not match:
        return None
    low, unit, high, high_unit = match.groups()
    factors = {'': 1, 'k': 1000, '千': 1000, '万': 10000}
    floor = float(low) * factors[unit or high_unit or '']
    if high and float(high) * factors[high_unit or unit or ''] < floor:
        return None
    return floor


def city_matches(value, selected):
    city = selected.strip().removesuffix('市').casefold()
    if not city:
        return True
    # Match city boundaries, allowing a province prefix and district suffix.
    return bool(re.search(r'(?:^|省|自治区|[、,，;/\s])' + re.escape(city) + r'(?:市|区|县|$|[、,，;/\s])', (value or '').casefold()))


def major_options(value):
    """Only split explicit source separators; retain compound major names."""
    values = []
    for part in re.split(r'[,，;；\n]+', value or ''):
        part = re.sub(r'^【(?:本科|硕士|博士|专科|大专|中专|高职)】', '', part.strip()).strip()
        if part and part not in {'/', '-', '不限'} and len(part) <= 200 and '【' not in part:
            values.append(part)
    return set(values)


def city_options(value):
    cities = set()
    for part in re.split(r'[,，、;/\s]+', value or ''):
        part = re.sub(r'^.*(?:省|自治区)', '', part)
        match = re.match(r'(.+?)市', part)
        if match:
            cities.add(match.group(1))
        elif part and part not in {'全国', '海外', '不限'} and len(part) <= 8 and not re.search(r'[省区县路号]', part):
            cities.add(part)
    return cities


def meets_constraints(job, criteria):
    if criteria.locations and not any(city_matches(job.get('location'), city) for city in criteria.locations):
        return False
    if criteria.positions and not position_matches(job, criteria.positions):
        return False
    if criteria.categories and job.get('category') not in {*criteria.categories, 'unspecified'}:
        return False
    for field, selected in [('industry', criteria.industries), ('job_function', criteria.job_functions), ('major', criteria.majors)]:
        values = major_options(job.get(field)) if field == 'major' else {job.get(field) or ''}
        if selected and not {value.casefold() for value in selected}.intersection(value.casefold() for value in values):
            return False
    if criteria.category != 'all' and job.get('category') not in {criteria.category, 'unspecified'}:
        return False
    if criteria.location.strip() and not city_matches(job.get('location'), criteria.location):
        return False
    if criteria.education and not education_matches(job.get('education'), criteria.education):
        return False
    if criteria.min_salary:
        floor = monthly_salary_floor(job.get('salary'))
        if floor is None or floor < criteria.min_salary:
            return False
    if criteria.keyword.strip():
        haystack = ' '.join(job.get(key, '') or '' for key in ('title', 'company', 'description'))
        if criteria.keyword.strip().casefold() not in haystack.casefold():
            return False
    for field in ('industry', 'job_function', 'major'):
        selected = getattr(criteria, field).strip().casefold()
        if selected and selected not in (job.get(field) or '').casefold():
            return False
    if criteria.published_days:
        try:
            parsed = datetime.fromisoformat(job.get('published_at', ''))
            published = parsed.astimezone(BEIJING_TZ).date() if parsed.tzinfo else parsed.date()
        except (TypeError, ValueError):
            return False
        age = (datetime.now(BEIJING_TZ).date() - published).days
        if not 0 <= age <= criteria.published_days:
            return False
    return True


def card_content_priority(job):
    """Prefer ready summaries containing both visible card sections."""
    summary = job.get('card_summary') or {}
    if summary.get('status') != 'ready':
        return 0
    present = lambda key: any(str(point.get('text') or '').strip() for point in summary.get(key, []) if isinstance(point, dict))
    return int(present('duties')) + int(present('qualifications'))
