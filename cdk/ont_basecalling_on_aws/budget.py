#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""
AWS Budget construct for cost monitoring and alerting.

Implements mitigation M4 from the threat model: Implement AWS Budgets alerts
for GPU compute spending.
Addresses threat T6 (excessive GPU compute costs from malicious or accidental overuse).
"""

from aws_cdk import aws_budgets as budgets, aws_sns as sns
from constructs import Construct


class Budget(Construct):

    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        budget_amount: float = 1000.0,
        budget_email: str = None,
    ):
        super().__init__(scope, construct_id)

        # SNS topic for budget alert notifications
        self.topic = sns.Topic(self, "BudgetAlertTopic", enforce_ssl=True)

        # Build subscribers list — email if provided
        subscribers = []
        if budget_email:
            subscribers.append(
                budgets.CfnBudget.SubscriberProperty(
                    address=budget_email,
                    subscription_type="EMAIL",
                )
            )

        # Notifications at 80% (WARNING) and 100% (CRITICAL)
        notifications_with_subscribers = [
            budgets.CfnBudget.NotificationWithSubscribersProperty(
                notification=budgets.CfnBudget.NotificationProperty(
                    comparison_operator="GREATER_THAN",
                    notification_type="ACTUAL",
                    threshold=80,
                    threshold_type="PERCENTAGE",
                ),
                subscribers=[
                    budgets.CfnBudget.SubscriberProperty(
                        address=self.topic.topic_arn,
                        subscription_type="SNS",
                    ),
                    *subscribers,
                ],
            ),
            budgets.CfnBudget.NotificationWithSubscribersProperty(
                notification=budgets.CfnBudget.NotificationProperty(
                    comparison_operator="GREATER_THAN",
                    notification_type="ACTUAL",
                    threshold=100,
                    threshold_type="PERCENTAGE",
                ),
                subscribers=[
                    budgets.CfnBudget.SubscriberProperty(
                        address=self.topic.topic_arn,
                        subscription_type="SNS",
                    ),
                    *subscribers,
                ],
            ),
        ]

        # Monthly cost budget
        self.budget = budgets.CfnBudget(
            self,
            "MonthlyBudget",
            budget=budgets.CfnBudget.BudgetDataProperty(
                budget_type="COST",
                time_unit="MONTHLY",
                budget_limit=budgets.CfnBudget.SpendProperty(
                    amount=budget_amount,
                    unit="USD",
                ),
            ),
            notifications_with_subscribers=notifications_with_subscribers,
        )
