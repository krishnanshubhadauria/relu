"""
SQLAlchemy models for Nike Products
"""
import uuid
from sqlalchemy import Column, String, Integer, Float, Text
from database import Base


def generate_uuid():
    return str(uuid.uuid4())


class NikeProduct(Base):
    __tablename__ = 'nike_products'
    
    id = Column(String(36), primary_key=True, default=generate_uuid)
    product_url = Column(Text, nullable=True, index=True)
    product_image_url = Column(Text, nullable=True)
    product_tagging = Column(String(100), nullable=True, index=True)
    product_name = Column(String(500), nullable=True, index=True)
    product_description = Column(String(500), nullable=True)
    available_colors = Column(String(50), nullable=True)
    original_price = Column(String(50), nullable=True)
    discount_price = Column(String(50), nullable=True)
    size_available = Column(Text, nullable=True)
    vouchers = Column(String(100), nullable=True)
    color_shown = Column(String(200), nullable=True)
    style_code = Column(String(50), nullable=True, index=True)
    rating_score = Column(String(20), nullable=True)
    review_count = Column(String(20), nullable=True)
    
    def to_dict(self):
        return {
            "id": self.id,
            "product_url": self.product_url,
            "product_image_url": self.product_image_url,
            "product_tagging": self.product_tagging,
            "product_name": self.product_name,
            "product_description": self.product_description,
            "available_colors": self.available_colors,
            "original_price": self.original_price,
            "discount_price": self.discount_price,
            "size_available": self.size_available,
            "vouchers": self.vouchers,
            "color_shown": self.color_shown,
            "style_code": self.style_code,
            "rating_score": self.rating_score,
            "review_count": self.review_count
        }
