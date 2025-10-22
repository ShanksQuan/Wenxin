from datetime import datetime, timedelta
import re
from app.models.user_info import beijing_time

def extract_time_reference(text):
    """从文本中提取时间参考并转换为具体时间"""
    now = beijing_time()  # 使用项目中已有的北京时间函数
    today = now.date()
    
    # 定义常见时间参考模式
    patterns = {
        r'明天': timedelta(days=1),
        r'后天': timedelta(days=2),
        r'昨天': timedelta(days=-1),
        r'前天': timedelta(days=-2),
        r'今天': timedelta(days=0)
    }
    
    # 检查文本中的时间参考
    for pattern, delta in patterns.items():
        if re.search(pattern, text):
            # 提取时间信息（如果有）
            time_match = re.search(r'(\d{1,2}):(\d{2})', text)
            if time_match:
                hour, minute = map(int, time_match.groups())
                result_time = datetime.combine(today + delta, datetime.min.time())
                result_time = result_time.replace(hour=hour, minute=minute)
                return result_time.strftime('%Y-%m-%d %H:%M')
            else:
                # 只有日期，没有时间
                return (today + delta).strftime('%Y-%m-%d')
    
    # 检查是否包含星期几
    weekdays = ['星期一', '星期二', '星期三', '星期四', '星期五', '星期六', '星期日']
    for i, weekday in enumerate(weekdays):
        if weekday in text:
            # 计算距离目标星期几的天数
            days_ahead = i - now.weekday()
            if days_ahead <= 0:  # 目标日期已过，取下周
                days_ahead += 7
            target_date = today + timedelta(days=days_ahead)
            return target_date.strftime('%Y-%m-%d')
    
    return None

def get_current_weekday():
    """获取当前星期几"""
    weekdays = ['星期一', '星期二', '星期三', '星期四', '星期五', '星期六', '星期日']
    return weekdays[beijing_time().weekday()]

def get_current_time_str():
    """获取当前时间字符串"""
    return beijing_time().strftime('%Y-%m-%d %H:%M:%S')