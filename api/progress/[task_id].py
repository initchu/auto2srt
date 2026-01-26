import os
import json
from flask import Flask, request, jsonify
from api.upload import tasks

def handler(request, task_id):
    """Vercel Serverless Function 入口 - 进度查询"""
    if request.method == 'GET':
        try:
            if task_id not in tasks:
                return jsonify({'success': False, 'message': '任务不存在'})
            
            task = tasks[task_id]
            
            # 构建响应
            response = {
                'success': True,
                'status': task['status'],
                'progress': task['progress'],
                'message': task['message'],
                'result': task.get('result'),
                'file_url': f'/api/download/{task_id}' if task.get('output_file') else None
            }
            
            return jsonify(response)
            
        except Exception as e:
            return jsonify({'success': False, 'message': f'获取进度失败: {str(e)}'})
    else:
        return jsonify({'success': False, 'message': '仅支持GET请求'})

# 为了本地测试
if __name__ == '__main__':
    app = Flask(__name__)
    
    @app.route('/api/progress/<task_id>', methods=['GET'])
    def get_progress(task_id):
        return handler(request, task_id)
    
    app.run(debug=True, port=5000)