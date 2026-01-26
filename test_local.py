import os
import json
import uuid
import base64
import requests
import threading
from flask import Flask, request, jsonify, send_file
from flask_cors import CORS
from werkzeug.utils import secure_filename
from moviepy.video.io.VideoFileClip import VideoFileClip
from dotenv import load_dotenv

# 加载环境变量
load_dotenv()

# 从环境变量获取默认配置
DEFAULT_APP_ID = os.getenv('APP_ID')
DEFAULT_ACCESS_TOKEN = os.getenv('ACCESS_TOKEN')

# 任务状态管理（使用内存存储）
tasks = {}

# 任务配置管理（存储每个任务的API配置）
task_configs = {}

# 确保数据目录存在
os.makedirs('./data', exist_ok=True)

# 任务状态管理（使用内存存储）
tasks = {}

# 火山引擎API配置
SUBMIT_URL = "https://openspeech-direct.zijieapi.com/api/v3/auc/bigmodel/submit"
QUERY_URL = "https://openspeech-direct.zijieapi.com/api/v3/auc/bigmodel/query"

app = Flask(__name__)

# 启用CORS
CORS(app)

# 前端页面路由
@app.route('/')
def index():
    return send_file('index.html')

# 文件上传路由
@app.route('/api/upload', methods=['POST'])
def upload():
    try:
        # 检查是否有文件
        if 'video' not in request.files:
            return jsonify({'success': False, 'message': '请选择视频文件'})
        
        file = request.files['video']
        
        # 检查文件是否为空
        if file.filename == '':
            return jsonify({'success': False, 'message': '请选择视频文件'})
        
        # 检查文件类型
        if not file.filename.endswith('.mp4'):
            return jsonify({'success': False, 'message': '仅支持MP4格式视频文件'})
        
        # 获取输出格式
        output_format = request.form.get('format', 'srt')
        if output_format not in ['srt', 'txt']:
            output_format = 'srt'
        
        # 获取API配置
        app_id = request.form.get('app_id', DEFAULT_APP_ID)
        access_token = request.form.get('access_token', DEFAULT_ACCESS_TOKEN)
        
        # 检查API配置
        if not app_id or not access_token:
            return jsonify({'success': False, 'message': '请在网页端配置API密钥'})
        
        # 生成唯一任务ID
        task_id = str(uuid.uuid4())
        
        # 保存文件
        filename = secure_filename(file.filename)
        video_path = os.path.join('./data', f'{task_id}.mp4')
        file.save(video_path)
        
        # 存储任务API配置
        task_configs[task_id] = {
            'app_id': app_id,
            'access_token': access_token
        }
        
        # 初始化任务状态
        tasks[task_id] = {
            'status': 'processing',
            'progress': 0,
            'message': '准备开始处理',
            'video_path': video_path,
            'output_format': output_format,
            'output_file': None,
            'result': None
        }
        
        # 启动后台处理线程
        threading.Thread(target=process_video, args=(task_id,)).start()
        
        return jsonify({'success': True, 'task_id': task_id})
        
    except Exception as e:
        return jsonify({'success': False, 'message': f'上传失败: {str(e)}'})

# 进度查询路由
@app.route('/api/progress/<task_id>', methods=['GET'])
def get_progress(task_id):
    if task_id not in tasks:
        return jsonify({'success': False, 'message': '任务不存在'})
    
    task = tasks[task_id]
    return jsonify({
        'success': True,
        'status': task['status'],
        'progress': task['progress'],
        'message': task['message'],
        'result': task.get('result'),
        'file_url': f'/api/download/{task_id}' if task.get('output_file') else None
    })

# 文件下载路由
@app.route('/api/download/<task_id>', methods=['GET'])
def download(task_id):
    if task_id not in tasks:
        return jsonify({'success': False, 'message': '任务不存在'})
    
    task = tasks[task_id]
    if not task.get('output_file'):
        return jsonify({'success': False, 'message': '文件不存在'})
    
    output_file = task['output_file']
    if not os.path.exists(output_file):
        return jsonify({'success': False, 'message': '文件不存在'})
    
    # 生成下载文件名
    if task['output_format'] == 'srt':
        download_name = f'{task_id}.srt'
    else:
        download_name = f'{task_id}.txt'
    
    return send_file(output_file, as_attachment=True, download_name=download_name)

# 提取音频

def extract_audio(video_path, audio_path):
    """从视频文件提取音频"""
    video = VideoFileClip(video_path)
    audio = video.audio
    audio.write_audiofile(audio_path, codec='mp3', fps=16000)
    audio.close()
    video.close()

# 将音频转换为base64

def audio_to_base64(audio_path):
    """将音频文件转换为base64编码"""
    with open(audio_path, 'rb') as f:
        audio_data = f.read()
    encoded = base64.b64encode(audio_data).decode('utf-8')
    return encoded

# 提交ASR任务

def submit_asr_task(audio_base64, app_id, access_token):
    """提交ASR任务"""
    task_id = str(uuid.uuid4())
    
    headers = {
        "X-Api-App-Key": app_id,
        "X-Api-Access-Key": access_token,
        "X-Api-Resource-Id": "volc.bigasr.auc",
        "X-Api-Request-Id": task_id,
        "X-Api-Sequence": "-1"
    }
    
    request_data = {
        "user": {
            "uid": "auto_srt_user"
        },
        "audio": {
            "data": audio_base64,
            "format": "mp3",
            "codec": "mp3",
            "rate": 16000,
            "channel": 1
        },
        "request": {
            "model_name": "bigmodel",
            "enable_punc": True,
            "enable_itn": True
        }
    }
    
    response = requests.post(SUBMIT_URL, data=json.dumps(request_data), headers=headers)
    
    status_code = response.headers.get("X-Api-Status-Code", "")
    if status_code == "20000000":
        x_tt_logid = response.headers.get("X-Tt-Logid", "")
        return task_id, x_tt_logid
    else:
        raise Exception(f"任务提交失败，状态码：{status_code}")

# 查询ASR任务结果

def query_asr_result(task_id, x_tt_logid, app_id, access_token):
    """查询ASR任务结果"""
    headers = {
        "X-Api-App-Key": app_id,
        "X-Api-Access-Key": access_token,
        "X-Api-Resource-Id": "volc.bigasr.auc",
        "X-Api-Request-Id": task_id,
        "X-Tt-Logid": x_tt_logid
    }
    
    max_retries = 120  # 最大重试次数
    retry_interval = 1  # 初始重试间隔
    
    for retry_count in range(max_retries):
        response = requests.post(QUERY_URL, data=json.dumps({}), headers=headers)
        
        if 'X-Api-Status-Code' in response.headers:
            code = response.headers["X-Api-Status-Code"]
            if code == '20000000':  # 任务完成
                return response.json()
            elif code != '20000001' and code != '20000002':  # 任务失败
                raise Exception(f"任务失败，错误码: {code}")
        else:
            raise Exception("查询失败")
        
        # 每10次重试增加等待时间，避免过于频繁的请求
        if (retry_count + 1) % 10 == 0:
            retry_interval += 1
        
        import time
        time.sleep(retry_interval)
    
    raise Exception(f"任务处理超时，已重试{max_retries}次")

# 转换为SRT格式

def convert_to_srt(result, output_path):
    """将ASR结果转换为SRT格式"""
    # 尝试从不同路径获取识别结果
    utterances = []
    if 'utterances' in result:
        utterances = result['utterances']
    elif 'result' in result and isinstance(result['result'], dict):
        if 'utterances' in result['result']:
            utterances = result['result']['utterances']
    elif 'response' in result and isinstance(result['response'], dict):
        if 'utterances' in result['response']:
            utterances = result['response']['utterances']
    
    with open(output_path, 'w', encoding='utf-8') as f:
        index = 1
        
        for utt in utterances:
            # 获取开始和结束时间，转换为SRT格式（HH:MM:SS,mmm）
            start_time = utt.get('start_time', 0) / 1000  # 转换为秒
            end_time = utt.get('end_time', 0) / 1000  # 转换为秒
            
            # 格式化时间
            def format_time(seconds):
                hours = int(seconds // 3600)
                minutes = int((seconds % 3600) // 60)
                secs = int(seconds % 60)
                ms = int((seconds % 1) * 1000)
                return f"{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}"
            
            # 写入SRT条目
            f.write(f"{index}\n")
            f.write(f"{format_time(start_time)} --> {format_time(end_time)}\n")
            f.write(f"{utt.get('text', '')}\n")
            f.write("\n")
            
            index += 1

# 转换为TXT格式

def convert_to_txt(result, output_path):
    """将ASR结果转换为纯文本TXT格式"""
    # 尝试从不同路径获取识别结果
    utterances = []
    if 'utterances' in result:
        utterances = result['utterances']
    elif 'result' in result and isinstance(result['result'], dict):
        if 'utterances' in result['result']:
            utterances = result['result']['utterances']
    elif 'response' in result and isinstance(result['response'], dict):
        if 'utterances' in result['response']:
            utterances = result['response']['utterances']
    
    with open(output_path, 'w', encoding='utf-8') as f:
        for utt in utterances:
            f.write(f"{utt.get('text', '')}\n")

# 处理视频文件

def process_video(task_id):
    """处理视频文件，生成字幕"""
    try:
        task = tasks[task_id]
        video_path = task['video_path']
        output_format = task['output_format']
        
        # 获取任务API配置
        config = task_configs.get(task_id, {})
        app_id = config.get('app_id', DEFAULT_APP_ID)
        access_token = config.get('access_token', DEFAULT_ACCESS_TOKEN)
        
        # 1. 提取音频
        task['progress'] = 10
        task['message'] = '正在提取音频...'
        
        temp_audio = os.path.join('./data', f'{task_id}_temp.mp3')
        extract_audio(video_path, temp_audio)
        
        # 2. 转换为base64
        task['progress'] = 30
        task['message'] = '正在处理音频...'
        audio_base64 = audio_to_base64(temp_audio)
        
        # 3. 提交ASR任务
        task['progress'] = 50
        task['message'] = '正在提交识别任务...'
        task_id_asr, x_tt_logid = submit_asr_task(audio_base64, app_id, access_token)
        
        # 4. 查询结果
        task['progress'] = 60
        task['message'] = '正在识别字幕...'
        result = query_asr_result(task_id_asr, x_tt_logid, app_id, access_token)
        
        # 5. 生成字幕文件
        task['progress'] = 80
        task['message'] = '正在生成字幕文件...'
        
        if output_format == 'srt':
            output_file = os.path.join('./data', f'{task_id}.srt')
            convert_to_srt(result, output_file)
        else:
            output_file = os.path.join('./data', f'{task_id}.txt')
            convert_to_txt(result, output_file)
        
        # 6. 读取结果内容
        task['progress'] = 90
        task['message'] = '正在整理结果...'
        
        with open(output_file, 'r', encoding='utf-8') as f:
            result_content = f.read()
        
        # 7. 更新任务状态
        task['status'] = 'completed'
        task['progress'] = 100
        task['message'] = '字幕生成完成'
        task['output_file'] = output_file
        task['result'] = result_content
        
        # 8. 清理临时文件
        if os.path.exists(temp_audio):
            os.remove(temp_audio)
        if os.path.exists(video_path):
            os.remove(video_path)
            
    except Exception as e:
        # 更新失败状态
        if task_id in tasks:
            tasks[task_id]['status'] = 'failed'
            tasks[task_id]['message'] = str(e)
        
        # 清理文件
        if 'temp_audio' in locals() and os.path.exists(temp_audio):
            os.remove(temp_audio)
        if 'video_path' in locals() and os.path.exists(video_path):
            os.remove(video_path)

if __name__ == '__main__':
    # 检查环境变量（仅作为默认值，现在可以通过网页端配置）
    if not DEFAULT_APP_ID or not DEFAULT_ACCESS_TOKEN:
        print("警告：.env文件中未配置APP_ID和ACCESS_TOKEN")
        print("但仍可通过网页端配置API密钥")
        print("请参考.env.example文件进行配置（可选）")
        # 不退出，因为可以通过网页端配置
    
    print("启动本地测试服务器...")
    print("访问地址: http://localhost:5000")
    print("按 Ctrl+C 停止服务器")
    
    # 启动服务器
    app.run(debug=True, host='0.0.0.0', port=5000)
