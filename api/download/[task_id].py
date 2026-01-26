import os
import json
from flask import Flask, request, send_file, jsonify
from api.upload import tasks

def handler(request, task_id):
    """Vercel Serverless Function 入口 - 文件下载"""
    if request.method == 'GET':
        try:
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
            
            # 发送文件
            return send_file(output_file, as_attachment=True, download_name=download_name)
            
        except Exception as e:
            return jsonify({'success': False, 'message': f'下载失败: {str(e)}'})
    else:
        return jsonify({'success': False, 'message': '仅支持GET请求'})

# 为了本地测试
if __name__ == '__main__':
    app = Flask(__name__)
    
    @app.route('/api/download/<task_id>', methods=['GET'])
    def download_file(task_id):
        return handler(request, task_id)
    
    app.run(debug=True, port=5000)