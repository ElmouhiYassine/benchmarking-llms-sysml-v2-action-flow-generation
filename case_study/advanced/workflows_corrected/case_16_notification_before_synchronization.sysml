private import ScalarValues::*;

package NotificationBeforeSynchronizationWorkflow {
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
        first handlePayment then notifyCustomer;

        join parallelJoin;
        first notifyCustomer then parallelJoin;
        first scheduleShipment then parallelJoin;
        first parallelJoin then done;
    }
}
