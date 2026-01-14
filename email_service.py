from sendgrid import SendGridAPIClient
from sendgrid.helpers.mail import Mail
import os
from typing import Optional, List
import logging
from datetime import datetime

logger = logging.getLogger(__name__)

class EmailService:
    def __init__(self):
        self.sg = SendGridAPIClient(api_key=os.getenv('SENDGRID_API_KEY'))
        self.sender_email = os.getenv('SENDER_EMAIL', 'noreply@pillar-elevator.com')
        self.app_url = os.getenv('APP_URL', '')
    
    async def send_email(self, to_emails: str | List[str], subject: str, content: str, content_type: str = "html"):
        """Send email via SendGrid"""
        try:
            message = Mail(
                from_email=self.sender_email,
                to_emails=to_emails,
                subject=subject,
                html_content=content if content_type == "html" else None,
                plain_text_content=content if content_type == "plain" else None
            )
            
            response = self.sg.send(message)
            logger.info(f"Email sent successfully: {response.status_code}")
            return response.status_code == 202
            
        except Exception as e:
            logger.error(f"Failed to send email: {str(e)}")
            return False
    
    async def send_work_order_notification(self, technician_email: str, work_order: dict, notification_type: str):
        """Send work order notification to technician"""
        if not technician_email:
            return False
            
        subject_map = {
            "assigned": f"Work Order Assigned: {work_order.get('title')}",
            "started": f"Work Order Started: {work_order.get('title')}",
            "completed": f"Work Order Completed: {work_order.get('title')}",
            "overdue": f"Overdue Work Order: {work_order.get('title')}"
        }
        
        subject = subject_map.get(notification_type, "Work Order Update")
        
        html_content = f"""
        <html>
        <body>
            <div style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto;">
                <div style="background-color: #1f2937; color: white; padding: 20px; text-align: center;">
                    <h1>🔧 Pillar Elevator CMMS</h1>
                </div>
                
                <div style="padding: 20px;">
                    <h2>Work Order {notification_type.title()}</h2>
                    
                    <div style="background-color: #f3f4f6; padding: 15px; border-radius: 8px; margin: 20px 0;">
                        <h3>{work_order.get('title')}</h3>
                        <p><strong>Description:</strong> {work_order.get('description', 'N/A')}</p>
                        <p><strong>Priority:</strong> <span style="text-transform: uppercase; color: {'#ef4444' if work_order.get('priority') == 'high' else '#f59e0b' if work_order.get('priority') == 'medium' else '#10b981'};">{work_order.get('priority', 'medium')}</span></p>
                        <p><strong>Scheduled Date:</strong> {work_order.get('scheduled_date', 'N/A')}</p>
                        <p><strong>Status:</strong> {work_order.get('status', 'N/A').title()}</p>
                    </div>
                    
                    <p>Please log into the CMMS system to view more details and update the work order status.</p>
                    
                    <div style="text-align: center; margin: 30px 0;">
                        <a href="{self.app_url}" 
                           style="background-color: #3b82f6; color: white; padding: 12px 24px; text-decoration: none; border-radius: 6px; display: inline-block;">
                            Open CMMS System
                        </a>
                    </div>
                </div>
                
                <div style="background-color: #f9fafb; padding: 15px; text-align: center; color: #6b7280; font-size: 12px;">
                    <p>This is an automated message from Pillar Elevator CMMS System</p>
                    <p>Generated at: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</p>
                </div>
            </div>
        </body>
        </html>
        """
        
        return await self.send_email(technician_email, subject, html_content)
    
    async def send_preventive_maintenance_reminder(self, technician_emails: List[str], schedule: dict, days_ahead: int = 1):
        """Send preventive maintenance reminder"""
        if not technician_emails:
            return False
            
        subject = f"Preventive Maintenance Reminder: {schedule.get('name')}"
        
        html_content = f"""
        <html>
        <body>
            <div style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto;">
                <div style="background-color: #059669; color: white; padding: 20px; text-align: center;">
                    <h1>🔧 Preventive Maintenance Reminder</h1>
                </div>
                
                <div style="padding: 20px;">
                    <h2>Scheduled Maintenance in {days_ahead} day{'s' if days_ahead > 1 else ''}</h2>
                    
                    <div style="background-color: #ecfdf5; padding: 15px; border-radius: 8px; margin: 20px 0; border-left: 4px solid #059669;">
                        <h3>{schedule.get('name')}</h3>
                        <p><strong>Description:</strong> {schedule.get('description', 'N/A')}</p>
                        <p><strong>Frequency:</strong> {schedule.get('frequency_type', 'N/A').title()}</p>
                        <p><strong>Next Execution:</strong> {schedule.get('next_execution', 'N/A')}</p>
                        <p><strong>Estimated Duration:</strong> {schedule.get('estimated_duration', 'N/A')} minutes</p>
                    </div>
                    
                    <div style="background-color: #fef3c7; padding: 15px; border-radius: 8px; margin: 20px 0;">
                        <h4>🌍 Environmental Factors:</h4>
                        <p><strong>Environment Condition:</strong> {schedule.get('environment_factor', 'normal').title()}</p>
                        <p><strong>Dust Level:</strong> {schedule.get('dust_level', 'low').title()}</p>
                        <p><strong>Moisture Level:</strong> {schedule.get('moisture_level', 'low').title()}</p>
                    </div>
                    
                    <p>Please prepare for this scheduled maintenance and ensure all necessary tools and parts are available.</p>
                    
                    <div style="text-align: center; margin: 30px 0;">
                        <a href="{self.app_url}" 
                           style="background-color: #059669; color: white; padding: 12px 24px; text-decoration: none; border-radius: 6px; display: inline-block;">
                            View in CMMS System
                        </a>
                    </div>
                </div>
                
                <div style="background-color: #f9fafb; padding: 15px; text-align: center; color: #6b7280; font-size: 12px;">
                    <p>This is an automated reminder from Pillar Elevator CMMS System</p>
                    <p>Generated at: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</p>
                </div>
            </div>
        </body>
        </html>
        """
        
        return await self.send_email(technician_emails, subject, html_content)
    
    async def send_daily_report(self, admin_emails: List[str], report_data: dict):
        """Send daily report to administrators"""
        if not admin_emails:
            return False
            
        subject = f"Daily CMMS Report - {datetime.now().strftime('%Y-%m-%d')}"
        
        html_content = f"""
        <html>
        <body>
            <div style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto;">
                <div style="background-color: #1f2937; color: white; padding: 20px; text-align: center;">
                    <h1>📊 Daily CMMS Report</h1>
                    <p>{datetime.now().strftime('%A, %B %d, %Y')}</p>
                </div>
                
                <div style="padding: 20px;">
                    <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 15px; margin: 20px 0;">
                        <div style="background-color: #dbeafe; padding: 15px; border-radius: 8px; text-align: center;">
                            <h3 style="margin: 0; color: #1e40af;">Total Lifts</h3>
                            <p style="font-size: 24px; font-weight: bold; margin: 5px 0;">{report_data.get('total_lifts', 0)}</p>
                        </div>
                        
                        <div style="background-color: #dcfce7; padding: 15px; border-radius: 8px; text-align: center;">
                            <h3 style="margin: 0; color: #166534;">Active Work Orders</h3>
                            <p style="font-size: 24px; font-weight: bold; margin: 5px 0;">{report_data.get('active_work_orders', 0)}</p>
                        </div>
                        
                        <div style="background-color: #fef3c7; padding: 15px; border-radius: 8px; text-align: center;">
                            <h3 style="margin: 0; color: #92400e;">Completed Today</h3>
                            <p style="font-size: 24px; font-weight: bold; margin: 5px 0;">{report_data.get('completed_today', 0)}</p>
                        </div>
                        
                        <div style="background-color: #fee2e2; padding: 15px; border-radius: 8px; text-align: center;">
                            <h3 style="margin: 0; color: #991b1b;">Overdue</h3>
                            <p style="font-size: 24px; font-weight: bold; margin: 5px 0;">{report_data.get('overdue_work_orders', 0)}</p>
                        </div>
                    </div>
                    
                    <div style="margin: 30px 0;">
                        <h3>📋 Recent Work Orders</h3>
                        <div style="background-color: #f9fafb; padding: 15px; border-radius: 8px;">
                            <ul style="margin: 0; padding-left: 20px;">
                                {"".join([f"<li>{wo.get('title', 'N/A')} - <strong>{wo.get('status', 'N/A').title()}</strong></li>" for wo in report_data.get('recent_work_orders', [])[:5]])}
                            </ul>
                        </div>
                    </div>
                    
                    <div style="text-align: center; margin: 30px 0;">
                        <a href="{self.app_url}" 
                           style="background-color: #1f2937; color: white; padding: 12px 24px; text-decoration: none; border-radius: 6px; display: inline-block;">
                            View Full Dashboard
                        </a>
                    </div>
                </div>
                
                <div style="background-color: #f9fafb; padding: 15px; text-align: center; color: #6b7280; font-size: 12px;">
                    <p>This is an automated daily report from Pillar Elevator CMMS System</p>
                    <p>Generated at: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</p>
                </div>
            </div>
        </body>
        </html>
        """
        
        return await self.send_email(admin_emails, subject, html_content)

# Create global email service instance
email_service = EmailService()