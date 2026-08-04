from datetime import datetime, timedelta
import re
from app.models.user_info import beijing_time

def extract_time_reference(text):
    """从文本中提取时间参考并转换为具体时间"""
    now = beijing_time()  # 使用项目中已有的北京时间函数
    today = now.date()
    current_year = now.year
    current_month = now.month
    
    # 定义常见时间参考模式
    patterns = {
        r'明天': timedelta(days=1),
        r'后天': timedelta(days=2),
        r'昨天': timedelta(days=-1),
        r'前天': timedelta(days=-2),
        r'今天': timedelta(days=0),
        r'大后天': timedelta(days=3),
        r'前天': timedelta(days=-2),
        r'大前天': timedelta(days=-3)
    }
    
    # 检查文本中的时间参考
    for pattern, delta in patterns.items():
        if re.search(pattern, text):
            # 提取时间信息（有多种格式）
            # 格式1：HH:MM
            time_match = re.search(r'(\d{1,2}):(\d{2})', text)
            if time_match:
                hour, minute = map(int, time_match.groups())
                result_time = datetime.combine(today + delta, datetime.min.time())
                result_time = result_time.replace(hour=hour, minute=minute)
                return result_time.strftime('%Y-%m-%d %H:%M')
            
            # 格式2：中文数字时间，如九点、十点半、下午三点
            # 中文数字到阿拉伯数字的映射
            cn_num_map = {
                '一': 1, '二': 2, '三': 3, '四': 4, '五': 5,
                '六': 6, '七': 7, '八': 8, '九': 9, '十': 10
            }
            
            # 匹配中文时间表示
            cn_time_pattern = r'(?:上午|下午)?\s*([一二三四五六七八九十])([点时])\s*(?:半|(?:[一二三四五六七八九十]?十?[一二三四五六七八九十]?)分)?'
            cn_time_match = re.search(cn_time_pattern, text)
            
            if cn_time_match:
                hour_cn = cn_time_match.group(1)
                hour = cn_num_map.get(hour_cn, 0)
                minute = 0
                
                # 检查是否有分钟部分
                full_match = cn_time_match.group(0)
                if '半' in full_match:
                    minute = 30
                elif '分' in full_match:
                    # 简单处理分钟（这里可以进一步完善对分钟的解析）
                    pass
                
                # 处理下午时间
                if '下午' in full_match and hour < 12:
                    hour += 12
                
                # 处理12小时制的特殊情况
                if '上午' in full_match and hour == 12:
                    hour = 0
                
                if 0 <= hour <= 23 and 0 <= minute <= 59:
                    result_time = datetime.combine(today + delta, datetime.min.time())
                    result_time = result_time.replace(hour=hour, minute=minute)
                    return result_time.strftime('%Y-%m-%d %H:%M')
            
            # 格式3：阿拉伯数字时间，如9点、10点半
            num_time_pattern = r'(?:上午|下午)?\s*(\d{1,2})(?:点|时)\s*(?:半|(?:\d{1,2})分)?'
            num_time_match = re.search(num_time_pattern, text)
            
            if num_time_match:
                hour = int(num_time_match.group(1))
                minute = 0
                
                # 检查是否有分钟部分
                full_match = num_time_match.group(0)
                if '半' in full_match:
                    minute = 30
                elif '分' in full_match:
                    # 简单处理分钟（这里可以进一步完善对分钟的解析）
                    pass
                
                # 处理下午时间
                if '下午' in full_match and hour < 12:
                    hour += 12
                
                # 处理12小时制的特殊情况
                if '上午' in full_match and hour == 12:
                    hour = 0
                
                if 0 <= hour <= 23 and 0 <= minute <= 59:
                    result_time = datetime.combine(today + delta, datetime.min.time())
                    result_time = result_time.replace(hour=hour, minute=minute)
                    return result_time.strftime('%Y-%m-%d %H:%M')
            
            # 只有日期，没有时间
            return (today + delta).strftime('%Y-%m-%d')
    
    # 检查是否包含星期几
    weekdays = ['星期一', '星期二', '星期三', '星期四', '星期五', '星期六', '星期日']
    for i, weekday in enumerate(weekdays):
        if re.search(weekday, text):
            # 计算距离目标星期几的天数
            days_ahead = i - now.weekday()
            if days_ahead <= 0:  # 目标日期已过，取下周
                days_ahead += 7
            
            # 处理"下周三"等情况
            if '下' + weekday in text and days_ahead <= 7:
                days_ahead += 7
            
            # 处理"上周一"等情况
            if '上' + weekday in text:
                days_ahead -= 7
                if days_ahead > 0:  # 确保是过去的时间
                    days_ahead -= 7
            
            target_date = today + timedelta(days=days_ahead)
            return target_date.strftime('%Y-%m-%d')
    
    # 处理"本周"、"下周"、"上周"等
    if re.search(r'本周', text):
        # 本周的起始是周一
        days_since_monday = now.weekday()
        monday = today - timedelta(days=days_since_monday)
        return monday.strftime('%Y-%m-%d')
    elif re.search(r'下周', text):
        days_since_monday = now.weekday()
        monday = today - timedelta(days=days_since_monday) + timedelta(days=7)
        return monday.strftime('%Y-%m-%d')
    elif re.search(r'上周', text):
        days_since_monday = now.weekday()
        monday = today - timedelta(days=days_since_monday) - timedelta(days=7)
        return monday.strftime('%Y-%m-%d')
    
    # 处理"月底"、"月初"
    if re.search(r'月底', text):
        # 获取下个月的第一天，然后减一天
        if current_month == 12:
            next_month = datetime(current_year + 1, 1, 1)
        else:
            next_month = datetime(current_year, current_month + 1, 1)
        last_day = (next_month - timedelta(days=1)).date()
        return last_day.strftime('%Y-%m-%d')
    elif re.search(r'月初', text):
        first_day = datetime(current_year, current_month, 1).date()
        return first_day.strftime('%Y-%m-%d')
    
    # 处理"下下个月"、"下个月"、"上个月"等
    if re.search(r'下下个月', text):
        if current_month == 11:
            target_month = 1
            target_year = current_year + 1
        elif current_month == 12:
            target_month = 2
            target_year = current_year + 1
        else:
            target_month = current_month + 2
            target_year = current_year
        return datetime(target_year, target_month, 1).date().strftime('%Y-%m-%d')
    elif re.search(r'下个月|下月', text):
        if current_month == 12:
            target_month = 1
            target_year = current_year + 1
        else:
            target_month = current_month + 1
            target_year = current_year
        return datetime(target_year, target_month, 1).date().strftime('%Y-%m-%d')
    elif re.search(r'上个月|上月', text):
        if current_month == 1:
            target_month = 12
            target_year = current_year - 1
        else:
            target_month = current_month - 1
            target_year = current_year
        return datetime(target_year, target_month, 1).date().strftime('%Y-%m-%d')
    
    # 处理"3天后"、"5天后"等
    days_match = re.search(r'(\d+)天后|(\d+)天后', text)
    if days_match:
        days = int(days_match.group(1) or days_match.group(2))
        target_date = today + timedelta(days=days)
        return target_date.strftime('%Y-%m-%d')
    
    # 处理"3天前"、"5天前"等
    days_ago_match = re.search(r'(\d+)天前|(\d+)天前', text)
    if days_ago_match:
        days = int(days_ago_match.group(1) or days_ago_match.group(2))
        target_date = today - timedelta(days=days)
        return target_date.strftime('%Y-%m-%d')
    
    # 处理中文数字时间格式，如九点、十点半、下午三点、十一点
    # 匹配中文时间表示，包括十一点、十二点等情况
    cn_time_pattern = r'(?:上午|下午)?\s*([一二三四五六七八九十]|十一|十二)([点时])\s*(?:半|(?:[一二三四五六七八九十]?十?[一二三四五六七八九十]?)分)?'
    cn_time_match = re.search(cn_time_pattern, text)
    if cn_time_match:
        period = cn_time_match.group(0)[:2] if cn_time_match.group(0).startswith('上午') or cn_time_match.group(0).startswith('下午') else ''
        hour_cn = cn_time_match.group(1)
        minute_part = cn_time_match.group(0)[cn_time_match.end():].strip()
        
        # 转换小时
        hour = cn_num_map.get(hour_cn, 0)
        
        # 处理下午
        if period == '下午' and hour < 12:
            hour += 12
        
        # 处理分钟
        minute = 30 if '半' in minute_part else 0
        if minute == 0:
            minute_match = re.search(r'(\d+)分', minute_part)
            if minute_match:
                minute = int(minute_match.group(1))
        
        # 检查日期参考词并组合时间
        for pattern, delta in patterns.items():
            if re.search(pattern, text):
                result_time = datetime.combine(today + delta, datetime.min.time())
                result_time = result_time.replace(hour=hour, minute=minute)
                return result_time.strftime('%Y-%m-%d %H:%M')
        
        # 如果没有日期参考，默认是今天
        result_time = datetime.combine(today, datetime.min.time())
        result_time = result_time.replace(hour=hour, minute=minute)
        return result_time.strftime('%Y-%m-%d %H:%M')
    
    # 处理具体日期格式：2023-12-25 或 2023/12/25 或 2023.12.25
    date_patterns = [
        r'(\d{4})[-/\.](\d{1,2})[-/\.](\d{1,2})',  # YYYY-MM-DD等
        r'(\d{1,2})[-/\.](\d{1,2})[-/\.](\d{4})',  # MM-DD-YYYY等
    ]
    
    for pattern in date_patterns:
        date_match = re.search(pattern, text)
        if date_match:
            try:
                # 尝试解析日期
                if len(date_match.groups()) == 3:
                    if int(date_match.group(1)) > 31:  # 年份在前
                        year, month, day = map(int, date_match.groups())
                    else:  # 月在前
                        month, day, year = map(int, date_match.groups())
                    # 尝试创建日期对象
                    result_date = datetime(year, month, day).date()
                    return result_date.strftime('%Y-%m-%d')
            except (ValueError, TypeError):
                continue
    
    # 无法解析出具体时间
    return None

def is_vague_time_reference(text):
    """判断文本是否包含模糊时间参考但无法解析为具体日期"""
    vague_patterns = [
        r'下个月|下月\d+号?',  # 下个月15号这种可以解析，但"下个月要请客"这种不行
        r'下下周',
        r'明年',
        r'明年\d+月',
        r'后年',
        r'月底前',
        r'下周左右',
        r'近期',
        r'很快',
        r'稍后',
        r'过段时间',
        r'不久之后',
        r'有时间',
        r'有空的时候'
    ]
    
    # 如果能解析出具体时间，就不是模糊时间
    if extract_time_reference(text):
        return False
    
    # 检查是否包含模糊时间模式
    for pattern in vague_patterns:
        if re.search(pattern, text):
            return True
    
    return False

def get_current_weekday():
    """获取当前星期几"""
    weekdays = ['星期一', '星期二', '星期三', '星期四', '星期五', '星期六', '星期日']
    return weekdays[beijing_time().weekday()]

def get_current_time_str():
    """获取当前时间字符串"""
    return beijing_time().strftime('%Y-%m-%d %H:%M:%S')