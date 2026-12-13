"""Shared feedback with original HTTP status codes and safe public messages."""
from flask import render_template
from werkzeug.exceptions import HTTPException


def error_page(message, status):
    return render_template('portal_error.html', message=message, status=status), status


def configure_feedback(app):
    def handle_error(error):
        messages = {
            400: 'The request was rejected. Reload the form and try again.',
            401: 'Please sign in before completing this action.',
            403: 'You do not have permission to complete this action.',
            404: 'The requested page or ticket was not found.',
            405: 'This action is not available for this page.',
            500: 'Something went wrong. Check your tickets before trying again.',
            503: 'The service is temporarily unavailable. Please try again later.',
        }
        status = error.code
        # Explicit validation errors contain actionable, developer-authored text.
        message = error.description if status == 400 else messages.get(status, 'The request could not be completed.')
        response, code = error_page(message, status)
        # Preserve protocol headers such as Allow on a 405 response.
        result = error.get_response()
        result.set_data(response)
        result.content_type = 'text/html; charset=utf-8'
        result.status_code = code
        return result

    app.register_error_handler(HTTPException, handle_error)
