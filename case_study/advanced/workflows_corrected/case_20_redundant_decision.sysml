private import ScalarValues::*;

package RedundantDecisionWorkflow {
    action def ProcessRequest {

        attribute isValid : Boolean;

        action collectRequest;
        action verifyRequest;
        action rejectRequest;
        action handlePayment;
        action scheduleShipment;
        action notifyCustomer;

        first start then collectRequest;
        first collectRequest then verifyRequest;

        decide validityDecision;
        first verifyRequest then validityDecision;
        first validityDecision;
            if isValid then parallelFork;
            else rejectRequest;
        first rejectRequest then done;

        fork parallelFork;
        first parallelFork then handlePayment;
        first parallelFork then scheduleShipment;

        join parallelJoin;
        first handlePayment then parallelJoin;
        first scheduleShipment then parallelJoin;

        decide notificationDecision;
        first parallelJoin then notificationDecision;
        first notificationDecision;
            if isValid then notifyCustomer;
            else notifyCustomer;
        first notifyCustomer then done;
    }
}
